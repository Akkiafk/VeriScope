"""Offline artifact and mocked database tests. The owner verifier exercises real SQL."""

from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import MagicMock, Mock

import psycopg
from psycopg.types.json import Jsonb
import pytest

from pipeline import corpus_database as database
from pipeline import corpus_persist as store
from pipeline import qasper_ingest as ingest
from pipeline.tests.test_qasper_ingest import pinned_fixture, rights


FIXTURE_ARGS = ("fixture-test", "integration_fixture")
EXPECTED_COUNTS = {"corpora": 1, "documents": 1, "chunks": 3}
SECRET = "never-print-this-synthetic-password"
CHUNKS_FILE = "retrieval/chunks.jsonl"


@pytest.fixture
def fixture_path(tmp_path):
    path = tmp_path / "corpus"
    ingest.write_artifacts(path, store.fixture_artifacts())
    return path


@pytest.fixture
def corpus(fixture_path):
    return store.load_corpus(fixture_path, *FIXTURE_ARGS)


@pytest.fixture
def qasper_bundle(tmp_path, pinned_fixture, rights):
    cache, dataset = pinned_fixture
    rights_path = tmp_path / "owner-rights.json"
    rights_path.write_bytes(ingest.json_bytes(rights))
    bundle, _ = ingest.build_artifacts(dataset, rights, ingest.ChunkConfig(18, 2), 10)
    output = tmp_path / "qasper"
    ingest.write_artifacts(output, bundle)
    return output, cache, rights_path


def test_fixture_preserves_ids_order_spans_and_content_hashes(fixture_path, corpus):
    assert corpus.counts == EXPECTED_COUNTS
    assert corpus.corpus[:4] == (*FIXTURE_ARGS, store.FIXTURE_DATASET, store.FIXTURE_VERSION)
    assert corpus.documents[0][1:4] == ("synthetic-probe", "integration_fixture", "synthetic-probe")
    assert corpus.documents[0][-5:] == ("synthetic", None, False, False, True)
    source_rows = [json.loads(line) for line in (fixture_path / CHUNKS_FILE).read_bytes().splitlines()]
    for ordinal, (actual, source) in enumerate(zip(corpus.chunks, source_rows, strict=True)):
        assert actual[1:5] == (source["chunk_id"], source["paper_id"], ordinal, source["text"])
        assert actual[8] == source["paragraph_spans"]
        assert actual[-1] == ingest.digest(actual[4].encode())


def test_ids_are_scoped_by_corpus_without_rewriting_chunk_or_document_ids(fixture_path, corpus):
    other = store.load_corpus(fixture_path, "fixture-other-version", "integration_fixture")
    assert other.corpus[0] != corpus.corpus[0]
    assert other.corpus[4] == corpus.corpus[4]
    assert [row[1:] for row in other.documents] == [row[1:] for row in corpus.documents]
    assert [row[1:] for row in other.chunks] == [row[1:] for row in corpus.chunks]


@pytest.mark.parametrize(("corpus_id", "purpose", "message"), [
    ("'unsafe", "integration_fixture", "identifier"),
    ("ordinary", "integration_fixture", "prefix"),
    ("fixture-test", "production_eligible", "prefix"),
    ("fixture-test", "unclassified", "purpose"),
    ("ordinary", "production_eligible", "original owner-reviewed"),
])
def test_fixture_designation_and_reserved_prefix(fixture_path, corpus_id, purpose, message):
    with pytest.raises(store.ArtifactError, match=message):
        store.load_corpus(fixture_path, corpus_id, purpose)


def test_clearance_replay_cannot_promote_fixture(fixture_path, qasper_bundle):
    _, cache, rights_path = qasper_bundle
    with pytest.raises(store.ArtifactError, match="supported QASPER release"):
        store.load_corpus(fixture_path, "eligible", "production_eligible", cache=cache, rights=rights_path)


def test_qasper_requires_original_clearance_and_keeps_only_retrieval_rows(qasper_bundle):
    path, cache, rights_path = qasper_bundle
    corpus = store.load_corpus(path, "qasper-reviewed", "production_eligible", cache=cache, rights=rights_path)
    assert corpus.corpus[1:4] == ("production_eligible", "qasper", ingest.VERSION)
    assert corpus.corpus[-1]["owner_clearance_sha256"] == ingest.digest(rights_path.read_bytes())
    assert {row[9] for row in corpus.documents} == {"train", "dev", "test"}
    assert all(row[-5] == "cleared" and row[-3:] == (True, True, True) for row in corpus.documents)
    assert "SENTINEL" not in repr(corpus)
    assert "provider_rights_evidence" not in repr(corpus)
    assert "selected_questions" not in corpus.corpus[-1]
    with pytest.raises(store.ArtifactError, match="original owner-reviewed clearance"):
        store.load_corpus(path, "qasper-reviewed", "production_eligible", cache=cache, rights=path / "rights.json")


@pytest.mark.parametrize("change", ["storage", "excerpts", "gemini", "unresolved", "source-digest", "provider-evidence"])
def test_qasper_rejects_content_after_rights_are_removed(qasper_bundle, change):
    path, cache, rights_path = qasper_bundle
    review = json.loads(rights_path.read_bytes())
    paper = review["papers"][0]
    if change in {"storage", "excerpts", "gemini"}:
        use = {"storage": "supabase_storage", "excerpts": "public_excerpts", "gemini": "gemini_processing"}[change]
        paper["approved_uses"][use] = False
    elif change == "unresolved":
        paper.update(status="unresolved", reason="Source match pending")
    elif change == "source-digest":
        paper["source_sha256"] = "0" * 64
    else:
        paper.pop("provider_rights_evidence")
    rights_path.write_bytes(ingest.json_bytes(review))
    with pytest.raises(store.ArtifactError, match="clearance|approved source replay"):
        store.load_corpus(path, "qasper-reviewed", "production_eligible", cache=cache, rights=rights_path)


def test_qasper_bundle_cannot_use_fixture_path(qasper_bundle):
    path, _, _ = qasper_bundle
    with pytest.raises(store.ArtifactError, match="approved source replay"):
        store.load_corpus(path, *FIXTURE_ARGS)


def rewrite_chunks(path: Path, rows: list[dict]) -> None:
    data = b"".join(map(ingest.json_bytes, rows))
    manifest_path = path / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["artifacts"][CHUNKS_FILE] = {"bytes": len(data), "sha256": ingest.digest(data)}
    manifest_path.write_bytes(ingest.json_bytes(manifest))
    (path / CHUNKS_FILE).write_bytes(data)


@pytest.mark.parametrize(("field", "value"), [
    ("paper_id", "missing-document"),
    ("chunk_id", "0" * 64),
    ("text", "Text substituted after clearance."),
    ("section_index", 42),
    ("paragraph_spans", [{"paragraph_index": 0, "char_start": 1, "char_end": 99}]),
    ("source_url", "https://example.invalid/replaced"),
    ("question", "Hidden annotation"),
    ("answers", [{"evidence": ["Hidden evidence"]}]),
])
def test_manifest_rehash_cannot_hide_incorrect_source_or_evaluation_fields(qasper_bundle, field, value):
    path, cache, rights_path = qasper_bundle
    rows = [json.loads(line) for line in BytesIO((path / CHUNKS_FILE).read_bytes())]
    rows[0][field] = value
    rewrite_chunks(path, rows)
    with pytest.raises(store.ArtifactError, match="approved source replay"):
        store.load_corpus(path, "qasper-reviewed", "production_eligible", cache=cache, rights=rights_path)


def test_manifest_detects_hash_mismatch_before_replay(fixture_path):
    chunks = fixture_path / CHUNKS_FILE
    chunks.write_bytes(chunks.read_bytes().replace(b"The reference", b"Some reference"))
    with pytest.raises(store.ArtifactError, match="hashes"):
        store.load_corpus(fixture_path, *FIXTURE_ARGS)


def test_rejects_evaluation_directory_extra_file_and_symlink(tmp_path, fixture_path):
    scoring = tmp_path / "scoring"
    scoring.mkdir()
    (scoring / "test.jsonl").write_text('{"qa":{"question":"private"}}\n')
    with pytest.raises(store.ArtifactError, match="Expected exactly"):
        store.load_corpus(scoring, *FIXTURE_ARGS)
    (fixture_path / "test.jsonl").write_bytes((scoring / "test.jsonl").read_bytes())
    with pytest.raises(store.ArtifactError, match="Expected exactly"):
        store.load_corpus(fixture_path, *FIXTURE_ARGS)
    (fixture_path / "test.jsonl").unlink()
    (fixture_path / CHUNKS_FILE).unlink()
    (fixture_path / CHUNKS_FILE).symlink_to(scoring / "test.jsonl")
    with pytest.raises(store.ArtifactError, match="regular files"):
        store.load_corpus(fixture_path, *FIXTURE_ARGS)


@pytest.mark.parametrize(("setting", "value", "message"), [
    ("MAX_CHUNKS", 2, "chunk limit"),
    ("MAX_CHUNKS_BYTES", 100, "byte limit"),
    ("MAX_METADATA_BYTES", 100, "byte limit"),
])
def test_validation_is_bounded(fixture_path, monkeypatch, setting, value, message):
    monkeypatch.setattr(store, setting, value)
    with pytest.raises(store.ArtifactError, match=message):
        store.load_corpus(fixture_path, *FIXTURE_ARGS)


def test_inserts_bound_fields_in_batches(corpus, monkeypatch):
    cursor = MagicMock()
    cursor.fetchone.return_value = (corpus.corpus[0],)
    monkeypatch.setattr(store, "BATCH_SIZE", 2)
    assert store.persist_rows(cursor, corpus) == "inserted"
    query, values = cursor.execute.call_args.args
    assert "%s" in query.as_string()
    assert corpus.corpus[0] not in query.as_string()
    assert values[0] == corpus.corpus[0]
    assert isinstance(values[-1], Jsonb)
    operations = cursor.executemany.call_args_list
    assert [len(call.args[1]) for call in operations] == [1, 2, 1]
    document_query, documents = operations[0].args
    assert "veriscope" in document_query.as_string() and corpus.documents[0][4] not in document_query.as_string()
    assert documents[0][5] == ["VeriScope fixture"]
    chunk_query, chunks = operations[1].args
    assert chunk_query.as_string().count("%s") == len(store.CHUNK_COLUMNS)
    assert corpus.chunks[0][4] not in chunk_query.as_string()
    assert chunks[0][4] == corpus.chunks[0][4]
    assert isinstance(chunks[0][8], Jsonb)


def existing_cursor(corpus, document_rows, chunk_rows):
    cursor = MagicMock()
    cursor.fetchone.side_effect = [None, corpus.corpus]
    cursor.__iter__.side_effect = [iter(document_rows), iter(chunk_rows)]
    return cursor


def test_identical_rerun_parameterizes_reads_without_child_writes(corpus):
    cursor = existing_cursor(corpus, corpus.documents, reversed(corpus.chunks))
    assert store.persist_rows(cursor, corpus) == "unchanged"
    cursor.executemany.assert_not_called()
    for call in cursor.execute.call_args_list[1:]:
        query, values = call.args
        assert "%s" in query.as_string()
        assert values == (corpus.corpus[0],)


def test_corpus_id_conflict_stops_before_reading_or_writing_children(corpus):
    cursor = MagicMock()
    cursor.fetchone.side_effect = [None, (*corpus.corpus[:4], "0" * 64, *corpus.corpus[5:])]
    with pytest.raises(store.CorpusConflict) as error:
        store.persist_rows(cursor, corpus)
    assert error.value.counts == {"corpora": 1}
    assert cursor.execute.call_count == 2
    cursor.executemany.assert_not_called()


def test_rerun_counts_missing_changed_and_extra_rows(corpus):
    first, second, third = corpus.chunks
    changed = (*first[:7], "Changed provenance", *first[8:])
    extra = (second[0], "0" * 64, *second[2:])
    cursor = existing_cursor(corpus, (), (changed, third, extra))
    with pytest.raises(store.CorpusConflict) as error:
        store.persist_rows(cursor, corpus)
    assert error.value.counts == {"documents": 1, "chunks": 3}
    cursor.executemany.assert_not_called()


def test_query_failure_exits_through_transaction_rollback(corpus, monkeypatch):
    events = []
    connection = MagicMock()
    connection.pgconn.ssl_in_use = True
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (corpus.corpus[0],)
    failure = psycopg.errors.CheckViolation(SECRET)
    cursor.executemany.side_effect = [None, failure]

    @contextmanager
    def transaction():
        try:
            yield
        except Exception:
            events.append("rollback")
            raise
        else:
            events.append("commit")

    connection.transaction.side_effect = transaction
    connection.close.side_effect = lambda: events.append("close")
    monkeypatch.setattr(store.psycopg, "connect", Mock(return_value=connection))
    with pytest.raises(psycopg.errors.CheckViolation):
        store.persist({}, corpus)
    assert events == ["rollback", "close"]
    assert cursor.executemany.call_count == 2


def load_args(fixture_path):
    return [
        "load", "--input", str(fixture_path), "--corpus-id", FIXTURE_ARGS[0], "--purpose", FIXTURE_ARGS[1],
    ]


def test_dry_run_does_not_load_credentials_or_write(fixture_path, monkeypatch, capsys):
    lookup = Mock(side_effect=AssertionError("no credentials on dry run"))
    monkeypatch.setattr(store, "connection_parameters", lookup)
    assert store.main([*load_args(fixture_path), "--dry-run"]) == 0
    lookup.assert_not_called()
    assert json.loads(capsys.readouterr().out)["validated"] == EXPECTED_COUNTS


def test_invalid_bundle_fails_before_database_configuration(fixture_path, monkeypatch, capsys):
    (fixture_path / "manifest.json").write_text(SECRET)
    lookup = Mock()
    monkeypatch.setattr(store, "connection_parameters", lookup)
    assert store.main(load_args(fixture_path)) == 2
    lookup.assert_not_called()
    output = capsys.readouterr().err
    assert json.loads(output)["rejected_bundles"] == 1
    assert SECRET not in output


@pytest.mark.parametrize("value", ["", f"postgresql://user:{SECRET}@host/db?sslmode=disable", SECRET])
def test_missing_and_unsafe_configuration_does_not_connect(fixture_path, monkeypatch, capsys, value):
    connect = Mock()
    monkeypatch.setattr(store.psycopg, "connect", connect)
    monkeypatch.setenv("SUPABASE_DB_URL", value)
    assert store.main(load_args(fixture_path)) == 2
    connect.assert_not_called()
    assert SECRET not in capsys.readouterr().err


@pytest.mark.parametrize("failure", [
    psycopg.OperationalError(SECRET), psycopg.errors.QueryCanceled(SECRET),
    psycopg.errors.LockNotAvailable(SECRET), psycopg.errors.InsufficientPrivilege(SECRET), RuntimeError(SECRET),
])
def test_database_errors_never_print_credentials_or_claim_insert(fixture_path, monkeypatch, capsys, failure):
    monkeypatch.setattr(store, "connection_parameters", lambda: {"password": SECRET})
    monkeypatch.setattr(store, "persist", Mock(side_effect=failure))
    assert store.main(load_args(fixture_path)) == 1
    captured = capsys.readouterr()
    assert SECRET not in captured.err and captured.out == ""


def test_cli_reports_conflicts_without_payload(fixture_path, monkeypatch, capsys):
    monkeypatch.setattr(store, "connection_parameters", dict)
    monkeypatch.setattr(store, "persist", Mock(side_effect=store.CorpusConflict({"chunks": 2})))
    assert store.main(load_args(fixture_path)) == 3
    assert json.loads(capsys.readouterr().err) == {"status": "conflict", "conflicting": {"chunks": 2}}


def test_database_inspect_is_read_only_and_does_not_guess_access(monkeypatch):
    connection = MagicMock()
    connection.pgconn.ssl_in_use = True
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (170012, "0.8.2", True, False)
    monkeypatch.setattr(database.psycopg, "connect", Mock(return_value=connection))
    assert database.run("inspect", {}) == {
        "status": "inspected_read_only", "postgres": "17.12", "pgvector": "0.8.2", "corpus_schema_exists": False,
    }
    assert cursor.execute.call_args_list[0].args == ("SET TRANSACTION READ ONLY",)
    cursor.executemany.assert_not_called()
    connection.close.assert_called_once()


@pytest.mark.parametrize("mismatch", ["user", "host", "port", "dbname", "PGHOSTADDR", "PGSERVICE"])
def test_owner_migration_checks_project_target_before_connecting(monkeypatch, capsys, mismatch):
    project_ref = "a" * 20
    parameters = {
        "user": f"postgres.{project_ref}", "password": SECRET,
        "host": "aws-0-ap-south-1.pooler.supabase.com", "port": "5432", "dbname": "postgres",
    }
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    monkeypatch.setattr(database, "connection_parameters", lambda: parameters)
    connect = Mock()
    monkeypatch.setattr(database.psycopg, "connect", connect)
    if mismatch.startswith("PG"):
        monkeypatch.setenv(mismatch, SECRET)
    else:
        parameters[mismatch] = SECRET
    assert database.main(["apply", "--project-ref", project_ref]) == 2
    connect.assert_not_called()
    assert SECRET not in capsys.readouterr().err


def test_owner_inspect_accepts_matching_project_with_verify_full(monkeypatch, capsys):
    project_ref = "a" * 20
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    monkeypatch.setenv("PGSSLROOTCERT", "/owner/supabase-ca.crt")
    monkeypatch.setenv(
        "SUPABASE_DB_URL",
        f"postgresql://postgres.{project_ref}:{SECRET}@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
        "?sslmode=verify-full",
    )
    run = Mock(return_value={"status": "inspected_read_only"})
    monkeypatch.setattr(database, "run", run)
    assert database.main(["inspect", "--project-ref", project_ref]) == 0
    assert run.call_args.args[1]["sslmode"] == "verify-full"
    assert SECRET not in capsys.readouterr().out
