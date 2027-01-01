"""Owner-authorized, bounded live retrieval check using fixed original synthetic content."""

import argparse
import asyncio
import json
import logging
import sys
from uuid import uuid4

from google import genai
from psycopg.rows import dict_row

from pipeline import qasper_ingest as ingest
from pipeline.corpus_database import verify_schema
from pipeline.corpus_embed import (
    DOCUMENT_TEMPLATE, LIVE_BUDGET, EmbeddingError, RequestBudget, connection_config, embed,
    open_database, read_api_key, store_embedding, verify_corpus,
)
from pipeline.corpus_persist import FIXTURE_DATASET, StorageError, check_manifest, persist_rows, set_limits, to_rows
from pipeline.corpus_retrieve import FIXTURE_SOURCE, STRATEGIES, RetrievalConfig, RetrievalError, retrieve_snapshot
from pipeline.gemini_diagnostic import gemini_http_options
from pipeline.qasper_source import Paper
from pipeline.supabase_diagnostic import ConfigurationError


PASSAGES = (
    ("insulation", "Retrofitting buildings",
     "Fiberglass insulation and sealed window gaps reduce heat loss from a dwelling during cold weather."),
    ("council", "Municipal meeting venue",
     "The town council rents a house for public meetings and stores archival maps in its basement."),
    ("sensor", "Prototype calibration",
     "The ZEPHYR-47 sensor requires a two-minute settling period before the pressure reading is recorded."),
    ("irrigation", "Watering plan",
     "A moisture probe starts drip irrigation when the soil around the tomato roots begins to dry."),
    ("textiles", "Fabric samples",
     "The weaver sorts bolts of cotton by color and marks the samples with removable paper tags."),
    ("optics", "Telescope alignment",
     "A technician adjusts the secondary mirror until the star image is centered in the eyepiece."),
)
QUERIES = ("house warmth", "ZEPHYR-47 settling period")


def retrieval_fixture(corpus_id: str, passages=PASSAGES):
    config = ingest.ChunkConfig(target_words=80, overlap_words=0)
    rights, chunks = [], []
    for name, title, content in passages:
        paper = Paper(f"synthetic-{name}", "synthetic", title, content, ())
        record = {
            "paper_id": paper.paper_id, "split": paper.split, "status": "synthetic", "title": title,
            "authors": ["VeriScope fixture"], "source_version": "1",
            "source_url": f"urn:veriscope:synthetic:retrieval:{name}:1",
            "source_sha256": ingest.source_digest(paper), "license_id": "synthetic", "license_url": None,
            "verified_on": None,
            "approved_uses": {"public_excerpts": False, "gemini_processing": False, "supabase_storage": True},
            "attribution": "Original VeriScope retrieval integration fixture.",
        }
        rights.append(record)
        chunks.extend(ingest.chunk_paper(paper, record, config, dataset_version="retrieval-1"))
    bundle, manifest = ingest.corpus_artifacts(chunks, rights, {
        "dataset_version": "retrieval-1", "archives_sha256": {},
        "chunker": {"version": ingest.CHUNKER_VERSION, "target_words": config.target_words, "overlap_words": 0},
        "selected_paper_ids": {"synthetic": [record["paper_id"] for record in rights]},
    })
    check_manifest(bundle)
    return to_rows(corpus_id, "integration_fixture", FIXTURE_DATASET, bundle, manifest, None)


def confirm_rollback(connection, corpus_id: str) -> None:
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        set_limits(cursor)
        cursor.execute("""
            SELECT EXISTS (SELECT 1 FROM veriscope.corpora WHERE corpus_id = %s)
                OR EXISTS (SELECT 1 FROM veriscope.documents WHERE corpus_id = %s)
                OR EXISTS (SELECT 1 FROM veriscope.chunks WHERE corpus_id = %s)
        """, (corpus_id, corpus_id, corpus_id))
        if cursor.fetchone() != (False,):
            raise StorageError("Fixture rollback could not be confirmed.")


async def verify(connection, models, budget: RequestBudget, report: dict) -> None:
    corpus_id = f"fixture-retrieval-{uuid4().hex}"
    corpus = retrieval_fixture(corpus_id)
    config = RetrievalConfig(top_k=3, candidate_depth=4)
    report.update(fixture_id=corpus_id, fixture_counts=corpus.counts, config=vars(config), queries=[])
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ WRITE")
        set_limits(cursor)
        verify_schema(cursor)
        if persist_rows(cursor, corpus) != "inserted":
            raise StorageError("Retrieval verification requires a fresh fixture identifier.")
        verify_corpus(cursor, corpus)
        cursor.execute("SELECT count(*) FROM veriscope.production_chunks WHERE corpus_id = %s", (corpus_id,))
        if cursor.fetchone() != (0,):
            raise StorageError("A retrieval fixture appeared in the production view.")
        report["production_view_fixture_rows"] = 0
        titles = {row[1]: row[4] for row in corpus.documents}
        for chunk in corpus.chunks:
            prompt = DOCUMENT_TEMPLATE.format(title=titles[chunk[2]], content=chunk[4])
            store_embedding(cursor, corpus_id, chunk[1], await embed(models, prompt, budget))
        report["document_embeddings"] = len(corpus.chunks)
        with connection.cursor(row_factory=dict_row) as results:
            for query in QUERIES:
                example = {"query": query}
                report["queries"].append(example)
                for strategy in STRATEGIES:
                    result = await retrieve_snapshot(results, query, corpus_id, strategy, config,
                                                     FIXTURE_SOURCE, models, budget)
                    example[strategy] = result
                    if not result["matches"] or any(row["corpus_id"] != corpus_id for row in result["matches"]):
                        raise RetrievalError("Fixture retrieval returned missing or unscoped results.")
    confirm_rollback(connection, corpus_id)
    report["rollback_confirmed"] = True
    if report["queries"][0]["bm25"]["matches"][0]["document_id"] != "synthetic-council":
        raise RetrievalError("The lexical fixture query missed its exact match.")
    for strategy in STRATEGIES:
        if report["queries"][1][strategy]["matches"][0]["document_id"] != "synthetic-sensor":
            raise RetrievalError("The sensor fixture query missed its expected first result.")


async def run(project_ref: str, budget: RequestBudget, report: dict) -> None:
    with open_database(connection_config(project_ref)) as connection:
        with genai.Client(api_key=read_api_key(), vertexai=False, http_options=gemini_http_options()) as client:
            async with client.aio as async_client:
                await verify(connection, async_client.models, budget, report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-ref", required=True)
    args = parser.parse_args(argv)
    budget = RequestBudget(LIVE_BUDGET)
    report = {}
    code = 0
    try:
        asyncio.run(run(args.project_ref, budget, report))
        report["status"] = "verified"
    except (ConfigurationError, EmbeddingError, StorageError, RetrievalError) as error:
        report.update(status="failed", detail=str(error))
        code = 1
    except Exception:
        report.update(status="failed", detail="Retrieval verification failed. Check connectivity and schema.")
        code = 1
    print(json.dumps({**report, "api_requests": budget.attempts, "embedding_inputs": budget.attempts,
                      "request_latency_ms": budget.latency_ms}, allow_nan=False),
          file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
