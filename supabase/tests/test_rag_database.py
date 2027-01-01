from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from threading import Barrier

import psycopg
from psycopg import errors, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import pytest

from pipeline.corpus_embed import DOCUMENT_CONFIG, MODEL
from pipeline.corpus_persist import Corpus, load_corpus, persist_rows
from pipeline.corpus_retrieve import PRODUCTION_SOURCE, dense_search
from pipeline.notes_ingest import CORPUS_ID, build_preview
from pipeline.qasper_ingest import write_artifacts


ROOT = Path(__file__).resolve().parents[2]
API_ROLE = "veriscope_rag_api"
VECTOR = [1] + [0] * 767


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    socket = os.environ.get("VERISCOPE_TEST_PG_SOCKET")
    if not socket:
        pytest.skip("Set VERISCOPE_TEST_PG_SOCKET for disposable pgvector integration.")
    assert Path(socket).is_absolute() and Path(socket).is_dir()
    config = dict(host=socket, port=os.environ["VERISCOPE_TEST_PG_PORT"],
                  dbname="veriscope_rag_test", autocommit=True, connect_timeout=3)

    source = ROOT / "corpora/veriscope-technical-notes/source-manifest.json"
    receipt = source.with_name("owner-authorization.json")
    bundle, _ = build_preview(source, authorization=receipt.read_bytes())
    path = tmp_path_factory.mktemp("approved") / "notes"
    write_artifacts(path, bundle)
    corpus = load_corpus(path, CORPUS_ID, "production_eligible", cache=source.parent, rights=receipt)

    with psycopg.connect(**config) as owner:
        for migration in sorted((ROOT / "supabase/migrations").glob("*.sql")):
            with owner.transaction():
                owner.execute(migration.read_text())
        with owner.transaction(), owner.cursor() as cursor:
            persist_rows(cursor, corpus)
            # Use an equally eligible second corpus, with an identical chunk ID and better score.
            other_id = "other-corpus"
            other = Corpus((other_id, *corpus.corpus[1:]), ((other_id, *corpus.documents[0][1:]),),
                           tuple((other_id, *row[1:]) for row in corpus.chunks if row[2] == corpus.documents[0][1]))
            persist_rows(cursor, other)
            for index, chunk in enumerate(sorted(corpus.chunks, key=lambda row: row[1])):
                vector = [[1, 0], [0, 1], [-1, 0]][index % 3] + [0] * 766
                cursor.execute("""
                    UPDATE veriscope.chunks SET embedding = %s::extensions.vector,
                        embedding_model = %s, embedding_config = %s, embedded_content_sha256 = content_sha256
                    WHERE chunk_id = %s AND corpus_id = %s
                    """, (json.dumps(vector), MODEL, Jsonb(DOCUMENT_CONFIG), chunk[1], CORPUS_ID))
            cursor.execute("""
                UPDATE veriscope.chunks SET embedding = %s::extensions.vector, embedding_model = %s,
                    embedding_config = %s, embedded_content_sha256 = content_sha256 WHERE corpus_id = %s
                """, (json.dumps(VECTOR), MODEL, Jsonb(DOCUMENT_CONFIG), other_id))
        assert not owner.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname = %s", (API_ROLE,)).fetchone()[0]
        owner.execute("ALTER ROLE veriscope_rag_api LOGIN")

        yield owner, config


@pytest.fixture
def connections(database):
    owner, config = database
    owner.execute("UPDATE veriscope_rag.control SET enabled = false, admissions = '{}'")
    with psycopg.connect(**config, user=API_ROLE) as api:
        yield owner, api


def search(connection, vector=None, hybrid=False):
    return connection.execute("SELECT * FROM veriscope_rag.search(%s, %s)", (vector, hybrid)).fetchall()


def test_kill_switch_and_restricted_grants(connections):
    owner, api = connections
    assert api.execute("SELECT veriscope_rag.ready(), veriscope_rag.admit()").fetchone() == (False, "unavailable")
    with pytest.raises(errors.ObjectNotInPrerequisiteState):
        search(api)
    for query in (
        "SELECT * FROM veriscope.corpora", "SELECT * FROM veriscope.documents",
        "SELECT * FROM veriscope.chunks", "SELECT * FROM veriscope.production_chunks",
        "SELECT * FROM veriscope_rag.control", "SELECT * FROM veriscope_rag.passages",
        "UPDATE veriscope_rag.control SET enabled = true",
        "CREATE TABLE veriscope_rag.unapproved (id int)",
    ):
        with pytest.raises(errors.InsufficientPrivilege):
            api.execute(query)
    for role in ("anon", "authenticated", "service_role"):
        with owner.transaction(force_rollback=True):
            owner.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
            assert not owner.execute(
                "SELECT has_schema_privilege(current_user, 'veriscope_rag', 'USAGE')",
            ).fetchone()[0]


def test_database_ranking_matches_python_and_corpus_is_pinned(connections):
    owner, api = connections
    owner.execute("UPDATE veriscope_rag.control SET enabled = true")
    assert api.execute("SELECT veriscope_rag.ready(), veriscope_rag.admit()").fetchone() == (True, "admitted")
    with owner.cursor(row_factory=dict_row) as cursor:
        expected = dense_search(cursor, PRODUCTION_SOURCE, (CORPUS_ID, MODEL, Jsonb(DOCUMENT_CONFIG)), VECTOR, 20)
    for hybrid, row_count, dense_count in ((False, 5, 5), (True, 32, 20)):
        rows = search(api, json.dumps(VECTOR), hybrid)
        assert len(rows) == row_count
        assert [row[0]["chunk_id"] for row in rows[:dense_count]] == [
            row["chunk_id"] for row in expected[:dense_count]
        ]
        assert [row[1] for row in rows[:dense_count]] == pytest.approx(
            [row["score"] for row in expected[:dense_count]], abs=1e-6,
        )
        assert [row[2] for row in rows[:dense_count]] == list(range(1, dense_count + 1))
        assert all(row[0]["corpus_id"] == CORPUS_ID for row in rows)
        assert all(row[1:] == (None, None) for row in rows[dense_count:])
    lexical = search(api)
    assert len(lexical) == 32
    assert all(row[0]["corpus_id"] == CORPUS_ID and row[1:] == (None, None) for row in lexical)
    with pytest.raises(errors.DataException):
        search(api, "[1]")
    for vector in (json.dumps([0] * 768), "x" * 24_577):
        with pytest.raises(errors.InvalidParameterValue):
            search(api, vector)


@pytest.mark.parametrize("change", [
    "UPDATE veriscope.corpora SET manifest_sha256 = repeat('a', 64) WHERE corpus_id = %s",
    "UPDATE veriscope.documents SET evaluation_split = 'held-out' WHERE corpus_id = %s",
    "UPDATE veriscope.documents SET attribution = repeat('a', 4097) WHERE corpus_id = %s",
    "UPDATE veriscope.chunks SET embedding_config = '{\"old\": true}' WHERE corpus_id = %s",
    """UPDATE veriscope.chunks SET embedding = NULL, embedding_model = NULL,
        embedding_config = NULL, embedded_content_sha256 = NULL WHERE corpus_id = %s""",
])
def test_ineligible_snapshot_fails_closed(connections, change):
    owner, api = connections
    with owner.transaction(force_rollback=True):
        owner.execute("UPDATE veriscope_rag.control SET enabled = true")
        owner.execute(change, (CORPUS_ID,))
        owner.execute("SET LOCAL ROLE veriscope_rag_api")
        assert owner.execute("SELECT veriscope_rag.ready(), veriscope_rag.admit()").fetchone() == (False, "unavailable")
        with owner.transaction(force_rollback=True), pytest.raises(errors.ObjectNotInPrerequisiteState):
            search(owner)
    assert api.execute("SELECT veriscope_rag.admit()").fetchone()[0] == "unavailable"


@pytest.mark.parametrize("previous, expected", [(0, 3), (19, 1), (20, 0)])
def test_atomic_minute_and_day_budgets(connections, database, previous, expected):
    owner, _ = connections
    _, config = database
    owner.execute("""
        UPDATE veriscope_rag.control SET enabled = true,
            admissions = array_fill(clock_timestamp() - interval '90 seconds', ARRAY[%s])
        """, (previous,))
    barrier = Barrier(8, timeout=5)

    def compete():
        with psycopg.connect(**config, user=API_ROLE) as api:
            barrier.wait()
            return api.execute("SELECT veriscope_rag.admit()").fetchone()[0]

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(lambda _: compete(), range(8)))
    assert outcomes.count("admitted") == expected
    assert outcomes.count("quota_exhausted") == 8 - expected
    assert owner.execute("SELECT cardinality(admissions) FROM veriscope_rag.control").fetchone()[0] == previous + expected


def test_expired_admissions_are_pruned(connections):
    owner, api = connections
    owner.execute("""
        UPDATE veriscope_rag.control SET enabled = true, admissions = ARRAY[
            clock_timestamp() - interval '25 hours',
            clock_timestamp() - interval '61 seconds',
            clock_timestamp() - interval '1 second'
        ]
        """)
    assert api.execute("SELECT veriscope_rag.admit()").fetchone()[0] == "admitted"
    assert owner.execute("SELECT cardinality(admissions) FROM veriscope_rag.control").fetchone()[0] == 3
