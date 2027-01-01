"""Verify Supabase connectivity and pgvector storage with synthetic data."""

import argparse
from contextlib import closing
import json
import logging
import math
import os
from pathlib import Path
import re
import sys

import psycopg
from psycopg.conninfo import conninfo_to_dict


ENV_KEY = "SUPABASE_DB_URL"
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
CONNECT_TIMEOUT_SECONDS = 10
STATEMENT_TIMEOUT_MS = 5_000
DIMENSIONS = 768
# Use absolute tolerance for float4 components and float8 cosine results, including zero.
ABS_TOLERANCE = 1e-6
VECTORS = {
    "A": (1, 0) + (0,) * (DIMENSIONS - 2),
    "B": (0, 1) + (0,) * (DIMENSIONS - 2),
    "C": (-1, 0) + (0,) * (DIMENSIONS - 2),
}


class ConfigurationError(Exception):
    """A configuration problem described without including credentials."""


class DiagnosticError(Exception):
    """A failed check described without including server-provided text."""


def read_env_file(path: Path, key: str = ENV_KEY) -> str:
    """Read only the named assignment from a dotenv file, without shell evaluation."""
    value = ""
    try:
        with path.open(encoding="utf-8") as source:
            for line in source:
                assignment = re.match(rf"^\s*(?:export\s+)?{re.escape(key)}\s*=\s*", line)
                if not assignment:
                    continue
                raw = line[assignment.end():].strip()
                match = re.fullmatch(r"""(?:"([^"]*)"|'([^']*)'|([^\s'"#]*))(?:\s+#.*)?""", raw)
                if match is None:
                    raise ConfigurationError("Invalid credential assignment in root .env.")
                value = next(group for group in match.groups() if group is not None)
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError):
        raise ConfigurationError("Could not read root .env.") from None
    return value


def connection_parameters() -> dict[str, str]:
    # An explicitly empty environment variable is a configuration error.
    value = (os.environ[ENV_KEY] if ENV_KEY in os.environ else read_env_file(ENV_FILE)).strip()
    if not value:
        raise ConfigurationError("Set SUPABASE_DB_URL in the environment or root .env.")
    invalid = "Expected a PostgreSQL URI with one TCP host, username, password and database."
    if not value.startswith(("postgresql://", "postgres://")) or any(c.isspace() or not c.isprintable() for c in value):
        raise ConfigurationError(invalid)
    try:
        parameters = conninfo_to_dict(value)
    except (psycopg.Error, ValueError):
        raise ConfigurationError(invalid) from None
    if not all(parameters.get(key) for key in ("host", "user", "password", "dbname")):
        raise ConfigurationError(invalid)
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", parameters["host"]):
        raise ConfigurationError(invalid)
    port = parameters.get("port", "5432")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ConfigurationError("SUPABASE_DB_URL has an invalid port.")
    if parameters.keys() - {"host", "port", "user", "password", "dbname", "sslmode"}:
        raise ConfigurationError("SUPABASE_DB_URL contains unsupported connection options.")
    sslmode = parameters.get("sslmode", "require")
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise ConfigurationError("SUPABASE_DB_URL must require TLS.")
    return {
        **parameters,
        "port": port,
        "sslmode": sslmode,
        "gssencmode": "disable",
        "connect_timeout": str(CONNECT_TIMEOUT_SECONDS),
    }


def validate_rows(rows: list[tuple]) -> None:
    if len(rows) != len(VECTORS):
        raise DiagnosticError("Expected exactly three stored rows.")
    if [row[0] for row in rows] != list(VECTORS):
        raise DiagnosticError("Unexpected cosine ranking. Expected A, B, C.")
    for expected_distance, (label, text, dimensions, distance, similarity) in enumerate(rows):
        components = json.loads(text)
        if dimensions != DIMENSIONS or not isinstance(components, list) or len(components) != DIMENSIONS:
            raise DiagnosticError("Expected 768 dimensions for each stored vector.")
        if any(
            type(actual) not in (int, float)
            or not math.isclose(actual, expected, abs_tol=ABS_TOLERANCE, rel_tol=0)
            for actual, expected in zip(components, VECTORS[label], strict=True)
        ):
            raise DiagnosticError("Stored vector components differ from the inserted values.")
        if not math.isclose(distance, expected_distance, abs_tol=ABS_TOLERANCE, rel_tol=0):
            raise DiagnosticError("Unexpected cosine distances. Expected 0, 1, 2.")
        if not math.isclose(similarity, 1 - expected_distance, abs_tol=ABS_TOLERANCE, rel_tol=0):
            raise DiagnosticError("Unexpected cosine similarities. Expected 1, 0, -1.")


def check_storage(cursor: psycopg.Cursor) -> tuple[int, str]:
    cursor.execute("""
        SELECT current_setting('server_version_num')::integer, e.extversion, n.nspname
        FROM (SELECT 1) AS probe
        LEFT JOIN pg_catalog.pg_extension AS e ON e.extname = 'vector'
        LEFT JOIN pg_catalog.pg_namespace AS n ON n.oid = e.extnamespace
        """)
    server_version, vector_version, schema = cursor.fetchone()
    if server_version < 100000:
        raise DiagnosticError("Expected a PostgreSQL server version of 10 or newer.")
    if schema != "extensions" or not vector_version:
        raise DiagnosticError("Expected pgvector in the extensions schema.")
    if not re.fullmatch(r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}", vector_version):
        raise DiagnosticError("Unexpected pgvector version format.")

    cursor.execute("""
        CREATE TEMP TABLE veriscope_vector_probe (
            label text PRIMARY KEY,
            embedding extensions.vector(768) NOT NULL
        ) ON COMMIT DROP
        """)
    cursor.executemany("""
        INSERT INTO pg_temp.veriscope_vector_probe (label, embedding)
        VALUES (%s, %s::extensions.vector)
        """, [(label, json.dumps(vector)) for label, vector in VECTORS.items()])
    cursor.execute("""
        WITH distances AS (
            SELECT stored.label, stored.embedding,
                   stored.embedding OPERATOR(extensions.<=>) reference.embedding AS distance
            FROM pg_temp.veriscope_vector_probe AS stored
            CROSS JOIN pg_temp.veriscope_vector_probe AS reference
            WHERE reference.label = 'A'
        )
        SELECT label, embedding::text, extensions.vector_dims(embedding),
               distance, 1 - distance
        FROM distances
        ORDER BY distance, label
        """)
    validate_rows(cursor.fetchall())
    return server_version, vector_version


def run(parameters: dict[str, str]) -> tuple[str, str]:
    with closing(psycopg.connect(**parameters)) as connection:
        if not connection.pgconn.ssl_in_use:
            raise DiagnosticError("The database connection did not negotiate TLS.")
        try:
            with connection.cursor() as cursor:
                # The first statement starts the transaction. Supabase's pooler
                # need not forward a libpq startup options parameter.
                cursor.execute(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
                server_version, vector_version = check_storage(cursor)
        finally:
            connection.rollback()

    major, minor = divmod(server_version, 10_000)
    return f"{major}.{minor}", vector_version


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        parameters = connection_parameters()
    except ConfigurationError as exc:
        print(f"Supabase FAIL | {exc}", file=sys.stderr)
        return 2
    try:
        postgres, pgvector = run(parameters)
    except DiagnosticError as exc:
        detail = str(exc)
    except psycopg.errors.QueryCanceled:
        detail = "PostgreSQL statement timed out or was canceled."
    except psycopg.errors.InsufficientPrivilege:
        detail = "Database role lacks permission for the storage check."
    except psycopg.errors.ConnectionTimeout:
        detail = "Database connection timed out."
    except psycopg.OperationalError:
        detail = "Database connection failed. Check the session pooler URI, credentials and network."
    except Exception:
        detail = "Database storage check failed unexpectedly."
    else:
        print(f"Supabase PASS | TLS, PostgreSQL {postgres}, pgvector {pgvector} (extensions)")
        print("pgvector PASS | 3 stored vectors, 768 dimensions, cosine distances A=0 B=1 C=2, rollback")
        return 0
    print(f"Supabase FAIL | {detail}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
