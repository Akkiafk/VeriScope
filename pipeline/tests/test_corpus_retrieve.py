import asyncio
import math
import os
from types import SimpleNamespace

from google.genai import errors
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import pytest

from pipeline.corpus_embed import DOCUMENT_CONFIG, EmbeddingError, RequestBudget, built_in_fixture, store_embedding
from pipeline.corpus_persist import persist_rows
from pipeline.corpus_retrieve import (
    FIXTURE_SOURCE, RetrievalConfig, RetrievalError, fuse, main, rank_bm25, retrieve, retrieve_snapshot,
)
from pipeline.retrieval_verify import retrieval_fixture


def passage(chunk_id, text="", corpus_id="fixture-test"):
    return {"chunk_id": chunk_id, "text": text, "corpus_id": corpus_id}


def test_bm25_matches_independent_scores():
    passages = [passage("a", "moon moon"), passage("b", "moon cloud"), passage("c", "cloud rain snow hail")]
    # N=3, df(moon)=2, avgdl=8/3. Length normalization is 39/32 for both matches.
    idf = math.log(1 + 1.5 / 2.5)
    expected = [idf * 5 / (2 + 39 / 32), idf * 2.5 / (1 + 39 / 32)]
    rows = rank_bm25(passages, "MOON ＭＯＯＮ", 10, 1.5, 0.75)
    assert [row["chunk_id"] for row in rows] == ["a", "b"]
    assert [row["score"] for row in rows] == pytest.approx(expected)
    assert rank_bm25(passages, "moon", 1, 0, 1)[0]["score"] == pytest.approx(idf)
    # df(cloud)=2, same IDF. With b=0 the second row matches both query terms.
    rows = rank_bm25(passages, "moon cloud", 2, 1, 0)
    assert [row["chunk_id"] for row in rows] == ["b", "a"]
    assert [row["score"] for row in rows] == pytest.approx([2 * idf, 4 * idf / 3])


@pytest.mark.parametrize("query", ["", "——", "unknown"])
def test_bm25_no_matches(query):
    assert rank_bm25([passage("a", "café")], query, 10, 1.5, 0.75) == []
    assert rank_bm25([], "café", 10, 1.5, 0.75) == []


def test_tokenization_ties_and_top_k():
    passages = [passage("b", "CAFE\u0301_42"), passage("a", "café-42")]
    assert rank_bm25(passages, "CAFÉ 42", 1, 1.5, 0.75)[0]["chunk_id"] == "a"


def test_rrf_uses_one_based_ranks_and_scoped_identities():
    a, b, c, d = passage("a"), passage("b"), passage("a", corpus_id="other"), passage("d")
    rows = fuse([a, b], [c, b, d], 4, 60)
    assert [(r["corpus_id"], r["chunk_id"], r["dense_rank"], r["bm25_rank"]) for r in rows] == [
        ("fixture-test", "b", 2, 2), ("fixture-test", "a", 1, None),
        ("other", "a", None, 1), ("fixture-test", "d", None, 3),
    ]
    assert [r["score"] for r in rows] == pytest.approx([2 / 62, 1 / 61, 1 / 61, 1 / 63])
    assert fuse([b], [a], 1, 0)[0]["chunk_id"] == "a"
    assert fuse([a], [], 1, 10)[0]["score"] == pytest.approx(1 / 11)
    assert fuse([], [], 10, 60) == []


@pytest.mark.parametrize("query", [None, [], "\x00", "\ud800", "x" * 8_001])
def test_malformed_query_never_uses_db_or_provider(query):
    with pytest.raises((RetrievalError, EmbeddingError)):
        asyncio.run(retrieve(None, query, "example", "dense"))


@pytest.mark.parametrize("query", ["", " \n\t"])
def test_blank_query_never_uses_db_or_provider(query):
    result = asyncio.run(retrieve(None, query, "example", "hybrid"))
    assert result["matches"] == []
    assert result["latency_ms"]["query_embedding_ms"] is None
    assert result["latency_ms"]["database_search_ms"] is None


@pytest.mark.parametrize("corpus_id, fixture", [("fixture-example", False), ("example", True), ("a' OR TRUE", False)])
def test_corpus_requires_explicit_scope(corpus_id, fixture):
    with pytest.raises(RetrievalError):
        asyncio.run(retrieve(None, "query", corpus_id, "dense", synthetic_fixture=fixture))


@pytest.mark.parametrize("options", [
    {"top_k": 0}, {"top_k": True}, {"top_k": 101}, {"k1": float("nan")}, {"b": float("inf")},
    {"candidate_depth": 1}, {"rrf_k": -1},
])
def test_invalid_configuration(options):
    with pytest.raises(RetrievalError):
        asyncio.run(retrieve(None, "", "corpus", "hybrid", config=RetrievalConfig(**options)))


def test_cli_empty_query_has_machine_readable_output(capsys):
    assert main(["bm25", "--project-ref", "unused", "--corpus-id", "empty", "--query", " "]) == 0
    assert '"matches": []' in capsys.readouterr().out


@pytest.fixture
def database():
    socket = os.getenv("VERISCOPE_TEST_PG_SOCKET")
    if not socket:
        pytest.skip("Set VERISCOPE_TEST_PG_SOCKET for disposable local pgvector integration.")
    if not os.path.isdir(socket) or not socket.startswith("/"):
        pytest.fail("Expected a local PostgreSQL Unix socket directory.")
    with psycopg.connect(host=socket, port=os.environ["VERISCOPE_TEST_PG_PORT"], dbname="postgres") as connection:
        yield connection


def unit_vector(x=1, y=0):
    return [x, y] + [0] * 766


class QueryModels:
    def __init__(self, failure=False):
        self.calls = []
        self.failure = failure

    async def embed_content(self, **kwargs):
        self.calls.append(kwargs)
        if self.failure:
            raise errors.ClientError(403, {"message": "private provider response"})
        return SimpleNamespace(embeddings=[SimpleNamespace(statistics=None, values=unit_vector())])


def test_exact_pgvector_rank_shared_eligibility_and_metadata(database):
    corpus = retrieval_fixture("fixture-exact")
    other = retrieval_fixture("fixture-other")
    chunks = {row[2]: row for row in corpus.chunks}
    with database.transaction(force_rollback=True), database.cursor() as cursor:
        assert persist_rows(cursor, corpus) == persist_rows(cursor, other) == "inserted"
        for name, vector in (("council", unit_vector()), ("insulation", unit_vector()),
                             ("textiles", unit_vector(-1)), ("sensor", unit_vector()), ("optics", unit_vector())):
            store_embedding(cursor, "fixture-exact", chunks[f"synthetic-{name}"][1], vector)
        store_embedding(cursor, "fixture-other", chunks["synthetic-irrigation"][1], unit_vector())
        cursor.execute("UPDATE veriscope.chunks SET embedding_model = %s WHERE corpus_id = %s AND chunk_id = %s",
                       ("old-model", "fixture-exact", chunks["synthetic-sensor"][1]))
        cursor.execute("UPDATE veriscope.chunks SET embedding_config = %s WHERE corpus_id = %s AND chunk_id = %s",
                       (Jsonb({**DOCUMENT_CONFIG, "query_template": "old"}),
                        "fixture-exact", chunks["synthetic-optics"][1]))
        with pytest.raises(psycopg.errors.CheckViolation), database.transaction():
            cursor.execute("""
                UPDATE veriscope.chunks SET embedded_content_sha256 = %s
                WHERE corpus_id = %s AND chunk_id = %s
                """, ("0" * 64, "fixture-exact", chunks["synthetic-council"][1]))
        with database.cursor(row_factory=dict_row) as results:
            models = QueryModels()

            def search(query, strategy, top_k=3, candidate_depth=3):
                return asyncio.run(retrieve_snapshot(
                    results, query, "fixture-exact", strategy,
                    RetrievalConfig(top_k=top_k, candidate_depth=candidate_depth), FIXTURE_SOURCE,
                    models, RequestBudget(3),
                ))

            dense = search("house", "dense")["matches"]
            tied = sorted(chunks[f"synthetic-{name}"][1] for name in ("council", "insulation"))
            assert [r["chunk_id"] for r in dense] == [*tied, chunks["synthetic-textiles"][1]]
            assert [r["score"] for r in dense] == pytest.approx([1, 1, -1])
            assert [r["rank"] for r in dense] == [1, 2, 3]
            assert search("house", "dense", 1)["matches"] == dense[:1]
            assert search("ZEPHYR telescope moisture", "bm25")["matches"] == []
            hybrid = search("house", "hybrid", 1)
            row, = hybrid["matches"]
            assert row["bm25_rank"] == 1
            assert row["dense_rank"] == tied.index(row["chunk_id"]) + 1
            assert row["score"] == pytest.approx(1 / 61 + 1 / (60 + row["dense_rank"]))
            council = chunks["synthetic-council"]
            assert (row["corpus_id"], row["document_id"], row["chunk_id"], row["text"]) == (
                "fixture-exact", "synthetic-council", council[1], council[4],
            )
            assert (row["part"], row["section_index"], row["section_heading"], row["paragraph_spans"]) == council[5:9]
            assert row["title"] == "Municipal meeting venue"
            assert row["source_url"] == "urn:veriscope:synthetic:retrieval:council:1"
            assert row["attribution"] == "Original VeriScope retrieval integration fixture."
            assert row["authors"] == ["VeriScope fixture"]
            assert row["license_id"] == "synthetic"
            assert all(value >= 0 for value in hybrid["latency_ms"].values())
            narrow = search("house", "hybrid", 1, candidate_depth=1)["matches"][0]
            assert narrow["chunk_id"] == tied[0]
            assert narrow["dense_rank"] == 1
            assert narrow["bm25_rank"] == (1 if council[1] == tied[0] else None)
            assert len(models.calls) == 4
            assert models.calls[0]["contents"] == "task: search result | query: house"


def test_public_interface_production_isolation_and_provider_failure(database):
    corpus = built_in_fixture("fixture-existing")
    with database.transaction(), database.cursor() as cursor:
        assert persist_rows(cursor, corpus) == "inserted"
        for chunk in corpus.chunks:
            store_embedding(cursor, corpus.corpus[0], chunk[1], unit_vector())
    # The disposable database belongs to this test run.
    for strategy in ("dense", "bm25", "hybrid"):
        assert asyncio.run(retrieve(database, "direction", "isolated", strategy))["matches"] == []
    lexical = asyncio.run(retrieve(database, "direction", "fixture-existing", "bm25", synthetic_fixture=True))
    assert len(lexical["matches"]) == 3
    assert lexical["latency_ms"]["query_embedding_ms"] is None
    models, budget = QueryModels(failure=True), RequestBudget(20)
    with pytest.raises(EmbeddingError, match="Gemini rejected the embedding request"):
        asyncio.run(retrieve(database, "direction", "fixture-existing", "hybrid", synthetic_fixture=True,
                             models=models, budget=budget))
    assert budget.attempts == 1
    assert len(models.calls) == 1
    with pytest.raises(EmbeddingError, match="Stored corpus differs"):
        asyncio.run(retrieve(database, "direction", "fixture-unverified", "bm25", synthetic_fixture=True))
