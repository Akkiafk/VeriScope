"""Offline dense, BM25 and reciprocal rank fusion retrieval."""

import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass
import json
import logging
import math
import re
import sys
from time import perf_counter
import unicodedata

from google import genai
from psycopg import Error, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from pipeline.corpus_embed import (
    DOCUMENT_CONFIG, MODEL, QUERY_TEMPLATE, EmbeddingError, RequestBudget, built_in_fixture,
    check_input_size, connection_config, embed, embedding_state_query, open_database, read_api_key, verify_corpus,
)
from pipeline.corpus_persist import MAX_CHUNKS, ArtifactError, StorageError, set_limits
from pipeline.gemini_diagnostic import gemini_http_options
from pipeline.supabase_diagnostic import ConfigurationError


STRATEGIES = ("dense", "bm25", "hybrid")
MAX_TOP_K = 100
MAX_CANDIDATES = 1_000
TOKEN = re.compile(r"[^\W_]+")
PASSAGE_COLUMNS = sql.SQL("""
    corpus_id, chunk_id, document_id, chunk_ordinal, text, part, section_index,
    section_heading, paragraph_spans, source_id, title, authors, source_url, source_version,
    license_id, license_url, attribution
""")
PRODUCTION_SOURCE = sql.SQL("veriscope.production_chunks")
# Only used after verifying the exact stored fixture or within the rollback verifier.
FIXTURE_SOURCE = sql.SQL("""
    (SELECT ch.*, d.source_id, d.title, d.authors, d.source_url, d.source_version,
            d.license_id, d.license_url, d.attribution
     FROM veriscope.chunks AS ch
     JOIN veriscope.documents AS d USING (corpus_id, document_id)
     JOIN veriscope.corpora AS c ON c.corpus_id = d.corpus_id AND c.purpose = d.purpose
     WHERE c.purpose = 'integration_fixture' AND d.rights_status = 'synthetic'
       AND d.supabase_storage_approved) AS fixture_chunks
""")
ELIGIBLE = sql.SQL(" WHERE corpus_id = %s AND (") + embedding_state_query() + sql.SQL(") = 'valid'")


class RetrievalError(ValueError):
    """A retrieval failure with a safe diagnostic."""


@dataclass(frozen=True)
class RetrievalConfig:
    top_k: int = 10
    k1: float = 1.5
    b: float = 0.75
    candidate_depth: int = 50
    rrf_k: int = 60

    def validate(self, strategy: str) -> None:
        if type(self.top_k) is not int or not 1 <= self.top_k <= MAX_TOP_K:
            raise RetrievalError(f"Top-k must be an integer from 1 to {MAX_TOP_K}.")
        if type(self.k1) not in (float, int) or not 0 <= self.k1 <= 100:
            raise RetrievalError("BM25 k1 must be between 0 and 100.")
        if type(self.b) not in (float, int) or not 0 <= self.b <= 1:
            raise RetrievalError("BM25 b must be between 0 and 1.")
        if type(self.candidate_depth) is not int or not 1 <= self.candidate_depth <= MAX_CANDIDATES:
            raise RetrievalError(f"Candidate depth must be an integer from 1 to {MAX_CANDIDATES}.")
        if strategy == "hybrid" and self.candidate_depth < self.top_k:
            raise RetrievalError("Hybrid candidate depth must be at least top-k.")
        if type(self.rrf_k) is not int or not 0 <= self.rrf_k <= 1_000_000:
            raise RetrievalError("RRF k must be an integer from 0 to 1000000.")


def validate_request(query: str, corpus_id: str, strategy: str, config: RetrievalConfig, fixture: bool) -> str:
    if strategy not in STRATEGIES:
        raise RetrievalError("Expected dense, bm25, or hybrid retrieval.")
    config.validate(strategy)
    if not isinstance(corpus_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", corpus_id):
        raise RetrievalError("Invalid corpus identifier.")
    if corpus_id.startswith("fixture-") != fixture:
        raise RetrievalError("Fixture retrieval requires an explicit synthetic fixture designation.")
    if not isinstance(query, str) or any(
        unicodedata.category(char) in ("Cc", "Cs") and char not in "\t\r\n" for char in query
    ):
        raise RetrievalError("Expected a text query without invalid control characters.")
    check_input_size(QUERY_TEMPLATE.format(content=query))
    return query.strip()


def tokenize(text: str) -> list[str]:
    return TOKEN.findall(unicodedata.normalize("NFKC", text).casefold())


def identity(passage: dict) -> tuple[str, str]:
    return passage["corpus_id"], passage["chunk_id"]


def rank_bm25(passages: list[dict], query: str, limit: int, k1: float, b: float) -> list[dict]:
    # Build postings for the distinct query terms. All passages contribute to length statistics.
    postings = {term: [] for term in sorted(set(tokenize(query)))}
    if not postings or not passages:
        return []
    lengths = []
    for i, passage in enumerate(passages):
        tokens = tokenize(passage["text"])
        lengths.append(len(tokens))
        for term, frequency in Counter(tokens).items():
            if term in postings:
                postings[term].append((i, frequency))
    if not any(postings.values()):
        return []
    size = len(passages)
    average_length = sum(lengths) / size
    scores = {}
    for matches in postings.values():
        df = len(matches)
        idf = math.log1p((size - df + 0.5) / (df + 0.5))
        for i, frequency in matches:
            normalization = k1 * (1 - b + b * lengths[i] / average_length)
            contribution = idf * frequency * (k1 + 1) / (frequency + normalization)
            scores[i] = scores.get(i, 0.0) + contribution
    order = sorted(scores, key=lambda i: (-scores[i], identity(passages[i])))
    return [{**passages[i], "score": scores[i]} for i in order[:limit]]


def fuse(dense: list[dict], bm25: list[dict], limit: int, rrf_k: int) -> list[dict]:
    candidates = {}
    for component, ranking in (("dense", dense), ("bm25", bm25)):
        for rank, row in enumerate(ranking, 1):
            candidate = candidates.setdefault(
                identity(row), {**row, "score": 0.0, "dense_rank": None, "bm25_rank": None},
            )
            candidate[f"{component}_rank"] = rank
            candidate["score"] += 1 / (rrf_k + rank)
    return sorted(candidates.values(), key=lambda row: (-row["score"], identity(row)))[:limit]


def dense_search(cursor, source: sql.SQL, params: tuple, vector: list[float], limit: int) -> list[dict]:
    # Materialize distances before sorting so even a future approximate index can't supply the ordering.
    cursor.execute(
        sql.SQL("""
            WITH distances AS MATERIALIZED (
                SELECT {columns}, embedding OPERATOR(extensions.<=>) %s::extensions.vector AS distance
                FROM {source} {eligible}
            )
            SELECT {columns}, 1 - distance AS score FROM distances
            ORDER BY distance, chunk_id COLLATE "C" LIMIT %s
        """).format(columns=PASSAGE_COLUMNS, source=source, eligible=ELIGIBLE),
        (json.dumps(vector), *params, limit),
    )
    return cursor.fetchall()


def lexical_passages(cursor, source: sql.SQL, params: tuple) -> list[dict]:
    cursor.execute(
        sql.SQL("SELECT {} FROM {} {} LIMIT %s").format(PASSAGE_COLUMNS, source, ELIGIBLE),
        (*params, MAX_CHUNKS + 1),
    )
    passages = cursor.fetchall()
    if len(passages) > MAX_CHUNKS:
        raise RetrievalError("The eligible corpus exceeds the offline BM25 chunk limit.")
    return passages


def elapsed(started: float) -> float:
    return round((perf_counter() - started) * 1_000, 3)


async def retrieve_snapshot(cursor, query, corpus_id, strategy, config, source, models, budget, *, query_embedder=None) -> dict:
    """Run a validated request inside the caller's consistent, corpus-scoped snapshot."""
    started = perf_counter()
    latency = dict.fromkeys(("query_embedding_ms", "database_search_ms", "bm25_scoring_ms", "fusion_ms"))
    rows = []
    if query:
        params = (corpus_id, MODEL, Jsonb(DOCUMENT_CONFIG))
        depth = config.candidate_depth if strategy == "hybrid" else config.top_k
        db_started = perf_counter()
        if strategy == "dense":
            cursor.execute(sql.SQL("SELECT 1 FROM {} {} LIMIT 1").format(source, ELIGIBLE), params)
            has_passages = cursor.fetchone() is not None
        else:
            passages = lexical_passages(cursor, source, params)
            has_passages = bool(passages)
        db_ms = (perf_counter() - db_started) * 1_000
        dense, bm25 = [], []
        if strategy != "bm25" and has_passages:
            stage = perf_counter()
            prompt = QUERY_TEMPLATE.format(content=query)
            if query_embedder is not None:
                vector = await query_embedder(prompt)
            else:
                if models is None or budget is None:
                    raise RetrievalError("Dense retrieval requires an embedding provider and request budget.")
                vector = await embed(models, prompt, budget)
            latency["query_embedding_ms"] = elapsed(stage)
            stage = perf_counter()
            dense = dense_search(cursor, source, params, vector, depth)
            db_ms += (perf_counter() - stage) * 1_000
        latency["database_search_ms"] = round(db_ms, 3)
        if strategy != "dense":
            stage = perf_counter()
            bm25 = rank_bm25(passages, query, depth, config.k1, config.b)
            latency["bm25_scoring_ms"] = elapsed(stage)
        if strategy == "hybrid":
            stage = perf_counter()
            rows = fuse(dense, bm25, config.top_k, config.rrf_k)
            latency["fusion_ms"] = elapsed(stage)
        else:
            rows = dense if strategy == "dense" else bm25
    matches = [{**row, "rank": rank} for rank, row in enumerate(rows, 1)]
    return {
        "corpus_id": corpus_id, "strategy": strategy, "matches": matches,
        "latency_ms": {**latency, "total_ms": elapsed(started)},
    }


async def retrieve(
    connection, query: str, corpus_id: str, strategy: str, *, config: RetrievalConfig = RetrievalConfig(),
    models=None, budget: RequestBudget | None = None, synthetic_fixture: bool = False,
) -> dict:
    """Retrieve in a read-only transaction on an idle connection supplied by the local caller."""
    query = validate_request(query, corpus_id, strategy, config, synthetic_fixture)
    if not query:
        return await retrieve_snapshot(None, query, corpus_id, strategy, config, PRODUCTION_SOURCE, models, budget)
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        set_limits(cursor)
        if synthetic_fixture:
            verify_corpus(cursor, built_in_fixture(corpus_id))
        with connection.cursor(row_factory=dict_row) as results:
            return await retrieve_snapshot(
                results, query, corpus_id, strategy, config,
                FIXTURE_SOURCE if synthetic_fixture else PRODUCTION_SOURCE, models, budget,
            )


async def run_cli(args, config: RetrievalConfig, budget: RequestBudget) -> dict:
    query = validate_request(args.query, args.corpus_id, args.strategy, config, args.synthetic_fixture)
    if not query:
        return await retrieve(None, query, args.corpus_id, args.strategy, config=config,
                              synthetic_fixture=args.synthetic_fixture)
    kwargs = {"config": config, "synthetic_fixture": args.synthetic_fixture}
    with open_database(connection_config(args.project_ref)) as connection:
        if args.strategy == "bm25":
            return await retrieve(connection, query, args.corpus_id, args.strategy, **kwargs)
        with genai.Client(api_key=read_api_key(), vertexai=False, http_options=gemini_http_options()) as client:
            async with client.aio as async_client:
                return await retrieve(connection, query, args.corpus_id, args.strategy,
                                      models=async_client.models, budget=budget, **kwargs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy", choices=STRATEGIES)
    parser.add_argument("--project-ref", required=True)
    parser.add_argument("--corpus-id", required=True)
    parser.add_argument("--query", required=True)
    parser.add_argument("--synthetic-fixture", action="store_true", help="Owner-only built-in fixture retrieval")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--k1", type=float, default=1.5)
    parser.add_argument("--b", type=float, default=0.75)
    parser.add_argument("--candidate-depth", type=int, default=50)
    parser.add_argument("--rrf-k", type=int, default=60)
    args = parser.parse_args(argv)
    config = RetrievalConfig(args.top_k, args.k1, args.b, args.candidate_depth, args.rrf_k)
    budget = RequestBudget(3)
    try:
        result = asyncio.run(run_cli(args, config, budget))
    except (ConfigurationError, ArtifactError, EmbeddingError, RetrievalError, StorageError) as error:
        print(json.dumps({"status": "failed", "detail": str(error), "api_requests": budget.attempts}), file=sys.stderr)
        return 1
    except Error:
        print(json.dumps({"status": "failed", "detail": "Database retrieval failed. Check connectivity and schema.",
                          "api_requests": budget.attempts}), file=sys.stderr)
        return 1
    except Exception:
        print(json.dumps({"status": "failed", "detail": "Retrieval failed. Check the provider and local configuration.",
                          "api_requests": budget.attempts}), file=sys.stderr)
        return 1
    print(json.dumps({**result, "api_requests": budget.attempts, "embedding_inputs": budget.attempts},
                     allow_nan=False))
    return 0


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
