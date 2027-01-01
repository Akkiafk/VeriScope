"""Inspect corpus storage or run the reviewed owner-only migration and verification."""

import argparse
from contextlib import closing
from dataclasses import replace
import json
import logging
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from pipeline.corpus_persist import (
    Corpus, CorpusConflict, StorageError, establish_tls, fixture_artifacts, load_corpus, persist_rows,
    report_error, set_limits,
)
from pipeline.qasper_ingest import write_artifacts
from pipeline.supabase_diagnostic import ConfigurationError, VECTORS, connection_parameters, validate_rows


MIGRATION = (
    Path(__file__).resolve().parents[1] / "supabase" / "migrations" / "20270101000000_corpus_storage.sql"
)


def inspect_database(cursor: psycopg.Cursor) -> dict:
    cursor.execute("""
        SELECT current_setting('server_version_num')::integer, e.extversion, n.nspname = 'extensions',
               to_regnamespace('veriscope') IS NOT NULL
        FROM pg_catalog.pg_extension AS e
        JOIN pg_catalog.pg_namespace AS n ON n.oid = e.extnamespace
        WHERE e.extname = 'vector'
        """)
    row = cursor.fetchone()
    if row is None or not row[2] or re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}", row[1]) is None:
        raise StorageError("Expected pgvector in the extensions schema.")
    version, vector, _, installed = row
    if version < 170000:
        raise StorageError("Expected PostgreSQL 17 or newer.")
    return {"postgres": "%d.%d" % divmod(version, 10_000), "pgvector": vector, "corpus_schema_exists": installed}


def verify_schema(cursor: psycopg.Cursor) -> None:
    cursor.execute("""
        SELECT c.relname, c.relkind, c.relrowsecurity,
               EXISTS (SELECT 1 FROM pg_catalog.pg_policy p WHERE p.polrelid = c.oid),
               coalesce('security_barrier=true' = ANY(c.reloptions), false)
        FROM pg_catalog.pg_class AS c
        WHERE c.relnamespace = 'veriscope'::regnamespace AND c.relkind IN ('r', 'v')
        ORDER BY c.relname
        """)
    if cursor.fetchall() != [
        ("chunks", "r", True, False, False),
        ("corpora", "r", True, False, False),
        ("documents", "r", True, False, False),
        ("production_chunks", "v", False, False, True),
    ]:
        raise StorageError("Unexpected corpus tables, RLS, or production view definition.")

    cursor.execute("""
        SELECT count(*), bool_or(
            has_schema_privilege(r.oid, 'veriscope', 'USAGE, CREATE')
            OR EXISTS (
                SELECT 1 FROM pg_catalog.pg_class AS c
                WHERE c.relnamespace = 'veriscope'::regnamespace AND c.relkind IN ('r', 'v')
                  AND (has_table_privilege(r.oid, c.oid,
                           'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN')
                       OR has_any_column_privilege(r.oid, c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'))
            )
        )
        FROM pg_catalog.pg_roles AS r
        WHERE r.rolname IN ('anon', 'authenticated', 'service_role')
        """)
    if cursor.fetchone() != (3, False):
        raise StorageError("Unexpected privileges for a Supabase API role.")

    cursor.execute("""
        SELECT a.atttypid = 'extensions.vector'::regtype, a.atttypmod,
               EXISTS (
                   SELECT 1 FROM pg_catalog.pg_index AS i
                   JOIN pg_catalog.pg_class AS idx ON idx.oid = i.indexrelid
                   JOIN pg_catalog.pg_am AS am ON am.oid = idx.relam
                   WHERE i.indrelid = a.attrelid AND am.amname IN ('hnsw', 'ivfflat')
               )
        FROM pg_catalog.pg_attribute AS a
        WHERE a.attrelid = 'veriscope.chunks'::regclass AND a.attname = 'embedding' AND NOT a.attisdropped
        """)
    if cursor.fetchone() != (True, 768, False):
        raise StorageError("Expected exact search storage using vector(768).")


def expect_constraint(
    connection: psycopg.Connection, cursor: psycopg.Cursor, error: type[psycopg.Error],
    query: str, parameters: tuple,
) -> None:
    try:
        with connection.transaction():
            cursor.execute(query, parameters)
    except error:
        return
    raise StorageError("A database constraint did not reject the synthetic probe.")


def verify_constraints(connection: psycopg.Connection, cursor: psycopg.Cursor, corpus_id: str) -> None:
    expect_constraint(connection, cursor, psycopg.errors.UniqueViolation, """
        INSERT INTO veriscope.chunks SELECT * FROM veriscope.chunks
        WHERE corpus_id = %s AND chunk_ordinal = 0
        """, (corpus_id,))
    expect_constraint(connection, cursor, psycopg.errors.UniqueViolation, """
        UPDATE veriscope.chunks SET chunk_ordinal = 0 WHERE corpus_id = %s AND chunk_ordinal = 1
        """, (corpus_id,))
    expect_constraint(connection, cursor, psycopg.errors.ForeignKeyViolation, """
        UPDATE veriscope.chunks SET document_id = %s WHERE corpus_id = %s
        """, ("synthetic-missing-document", corpus_id))
    # Changing the relationship on the document itself would also hit its chunk
    # references. A copied row isolates the FK to the parent corpus.
    expect_constraint(connection, cursor, psycopg.errors.ForeignKeyViolation, """
        INSERT INTO veriscope.documents
        SELECT %s, document_id, purpose, source_id, title, authors, source_url, source_version,
               source_sha256, evaluation_split, license_id, license_url, attribution, rights_status,
               rights_verified_on, public_excerpts_approved, gemini_processing_approved, supabase_storage_approved
        FROM veriscope.documents WHERE corpus_id = %s
        """, (corpus_id + "-missing", corpus_id))
    expect_constraint(connection, cursor, psycopg.errors.CheckViolation, """
        UPDATE veriscope.corpora SET purpose = 'production_eligible' WHERE corpus_id = %s
        """, (corpus_id,))
    expect_constraint(connection, cursor, psycopg.errors.CheckViolation, """
        UPDATE veriscope.documents SET public_excerpts_approved = true WHERE corpus_id = %s
        """, (corpus_id,))
    expect_constraint(connection, cursor, psycopg.errors.CheckViolation, """
        UPDATE veriscope.chunks SET text = %s WHERE corpus_id = %s
        """, ("Stale content hash.", corpus_id))


def store_probe_vectors(cursor: psycopg.Cursor, corpus_id: str) -> None:
    cursor.executemany("""
        UPDATE veriscope.chunks
        SET embedding = %s::extensions.vector, embedding_model = %s,
            embedding_config = %s, embedded_content_sha256 = content_sha256
        WHERE corpus_id = %s AND chunk_ordinal = %s
        """, [
        (json.dumps(vector), "veriscope-synthetic", Jsonb({"dimensions": len(vector)}), corpus_id, ordinal)
        for ordinal, vector in enumerate(VECTORS.values())
    ])


def verify_cosine(cursor: psycopg.Cursor, corpus_id: str) -> None:
    cursor.execute("""
        WITH distances AS (
            SELECT chr(65 + chunk_ordinal) AS label, embedding,
                   embedding OPERATOR(extensions.<=>) %s::extensions.vector AS distance
            FROM veriscope.chunks WHERE corpus_id = %s
        )
        SELECT label, embedding::text, extensions.vector_dims(embedding), distance, 1 - distance
        FROM distances ORDER BY distance, label
        """, (json.dumps(VECTORS["A"]), corpus_id))
    validate_rows(cursor.fetchall())


def verify_storage(connection: psycopg.Connection, corpus: Corpus) -> None:
    corpus_id = corpus.corpus[0]
    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ WRITE")
        set_limits(cursor)
        verify_schema(cursor)
        if persist_rows(cursor, corpus) != "inserted":
            raise StorageError("Fixture verification requires a fresh corpus identifier.")
        verify_constraints(connection, cursor, corpus_id)
        store_probe_vectors(cursor, corpus_id)
        if persist_rows(cursor, corpus) != "unchanged":
            raise StorageError("The repeated fixture load did not recognize unchanged records.")
        verify_cosine(cursor, corpus_id)
        expect_constraint(connection, cursor, psycopg.errors.CheckViolation, """
            UPDATE veriscope.chunks SET embedded_content_sha256 = %s WHERE corpus_id = %s
        """, ("0" * 64, corpus_id))
        cursor.execute("SELECT count(*) FROM veriscope.production_chunks WHERE corpus_id = %s", (corpus_id,))
        if cursor.fetchone() != (0,):
            raise StorageError("An integration fixture appeared in the production view.")

        # Simulate a different release arriving under this already-stored identifier.
        changed = (*corpus.corpus[:4], "0" * 64, *corpus.corpus[5:])
        try:
            persist_rows(cursor, replace(corpus, corpus=changed))
        except CorpusConflict as error:
            if error.counts != {"corpora": 1}:
                raise
        else:
            raise StorageError("An existing corpus identifier accepted conflicting content.")

    with connection.transaction(force_rollback=True), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        set_limits(cursor)
        cursor.execute("""
            SELECT EXISTS (SELECT 1 FROM veriscope.corpora WHERE corpus_id = %s)
                OR EXISTS (SELECT 1 FROM veriscope.documents WHERE corpus_id = %s)
                OR EXISTS (SELECT 1 FROM veriscope.chunks WHERE corpus_id = %s)
            """, (corpus_id, corpus_id, corpus_id))
        if cursor.fetchone() != (False,):
            raise StorageError("Fixture rollback did not restore the previous database state.")


def run(command: str, parameters: dict[str, str]) -> dict:
    if command == "verify":
        with TemporaryDirectory(prefix="veriscope-corpus-") as tmp:
            fixture = Path(tmp) / "corpus"
            write_artifacts(fixture, fixture_artifacts())
            corpus = load_corpus(fixture, f"fixture-verify-{uuid4().hex}", "integration_fixture")
    with closing(psycopg.connect(**parameters)) as connection:
        establish_tls(connection)
        if command == "verify":
            verify_storage(connection, corpus)
            return {"status": "verified", "fixture_rows_rolled_back": corpus.counts, "cosine_distances": [0, 1, 2]}
        with connection.transaction(), connection.cursor() as cursor:
            if command == "inspect":
                cursor.execute("SET TRANSACTION READ ONLY")
            set_limits(cursor)
            observed = inspect_database(cursor)
            if command == "inspect":
                return {"status": "inspected_read_only", **observed}
            if observed["corpus_schema_exists"]:
                raise StorageError("The veriscope schema already exists. Review it before any further migration.")
            cursor.execute(MIGRATION.read_text(encoding="utf-8"), prepare=False)
            verify_schema(cursor)
        return {"status": "applied", "migration": MIGRATION.name}


def owner_connection_parameters(project_ref: str) -> dict[str, str]:
    parameters = connection_parameters()
    if os.environ.get("PGHOSTADDR") or os.environ.get("PGSERVICE"):
        raise ConfigurationError("Unset PGHOSTADDR and PGSERVICE before running the owner commands.")
    if (
        re.fullmatch(r"[a-z0-9]{20}", project_ref) is None
        or parameters["user"] != f"postgres.{project_ref}"
        or re.fullmatch(r"[a-z]+-[0-9]+-[a-z0-9-]+\.pooler\.supabase\.com", parameters["host"]) is None
        or parameters["port"] != "5432"
        or parameters["dbname"] != "postgres"
    ):
        raise ConfigurationError("Expected the owner session-pooler URI for the specified Supabase project.")
    return parameters


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("inspect", "apply", "verify"))
    parser.add_argument("--project-ref", required=True, help="Project reference from the target Supabase dashboard")
    args = parser.parse_args(argv)
    try:
        result = run(args.command, owner_connection_parameters(args.project_ref))
    except Exception as error:
        return report_error(error)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
