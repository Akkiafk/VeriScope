"""Generate and persist embeddings for a verified, stored corpus."""

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import json
import logging
import math
import os
from pathlib import Path
import re
import struct
import sys
from time import perf_counter
from uuid import uuid4

import httpx2
import psycopg
from google import genai
from google.genai import errors, types
from psycopg import sql
from psycopg.types.json import Jsonb

from pipeline.corpus_database import owner_connection_parameters, verify_schema
from pipeline.corpus_persist import (
    CHUNK_COLUMNS, CORPUS_COLUMNS, DOCUMENT_COLUMNS, FIXTURE_DATASET,
    ArtifactError, Corpus, check_manifest, count_conflicts, establish_tls, fixture_artifacts, load_corpus,
    persist_rows, read_query, set_limits, to_rows,
)
from pipeline.gemini_diagnostic import EMBEDDING_DIMENSIONS, EMBEDDING_MODELS, TIMEOUT_SECONDS, gemini_http_options
from pipeline.supabase_diagnostic import ENV_FILE, ConfigurationError, read_env_file


MODEL = EMBEDDING_MODELS[0]
DOCUMENT_TEMPLATE = "title: {title} | text: {content}"
QUERY_TEMPLATE = "task: search result | query: {content}"
DOCUMENT_CONFIG = {
    "api_version": "v1beta",
    "output_dimensionality": EMBEDDING_DIMENSIONS,
    "document_template": DOCUMENT_TEMPLATE,
    "query_template": QUERY_TEMPLATE,
}
MAX_INPUT_BYTES = 8_000
MAX_ATTEMPTS = 3
MAX_RETRY_WAIT = 15
LIVE_BUDGET = 20
TRANSIENT_CODES = {408, 429, 500, 502, 503, 504}


class EmbeddingError(Exception):
    """A failure with a fixed, safe diagnostic."""


class GeminiRequestError(Exception):
    """A sanitized failure from a bounded Gemini request."""


class BudgetExhausted(EmbeddingError):
    pass


def validate_vector(values: list[float]) -> list[float]:
    if len(values) != EMBEDDING_DIMENSIONS:
        raise EmbeddingError("Expected a 768-dimensional embedding.")
    if any(type(value) not in (int, float) or not -3.4028234663852886e38 <= value <= 3.4028234663852886e38
           for value in values):
        raise EmbeddingError("Expected finite numeric embedding values representable in pgvector.")
    # Validate the representation that will actually be stored in vector(768).
    rounded = list(struct.unpack(f"{EMBEDDING_DIMENSIONS}f", struct.pack(f"{EMBEDDING_DIMENSIONS}f", *values)))
    if not any(rounded):
        raise EmbeddingError("Expected a nonzero vector for cosine similarity.")
    return rounded


def retry_after(error: errors.APIError) -> float:
    response = error.response
    value = response.headers.get("Retry-After", "") if response is not None else ""
    if re.fullmatch(r"[0-9]+", value):
        return float(value)
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=UTC)
        return max(0, (date - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 0


@dataclass
class RequestBudget:
    limit: int
    latency_ms: list[int] = field(default_factory=list)
    attempts: int = 0
    retries: int = 0
    failed_attempts: int = 0
    shared: "RequestBudget | None" = None
    min_interval_seconds: float = 0
    last_start: float | None = field(default=None, init=False, repr=False)

    @property
    def remaining(self) -> int:
        remaining = self.limit - self.attempts
        return min(remaining, self.shared.remaining) if self.shared is not None else remaining

    def consume(self) -> None:
        if self.remaining <= 0:
            raise BudgetExhausted("The request budget was exhausted. Resume with a new budget.")
        if self.shared is not None:
            self.shared.consume()
        self.attempts += 1


async def gemini_request[T](send: Callable[[], Awaitable[T]], budget: RequestBudget, *, operation: str) -> T:
    """Apply the shared timeout, transient retry policy and per-attempt budget."""
    for attempt in range(MAX_ATTEMPTS):
        if budget.remaining <= 0:
            raise BudgetExhausted("The request budget was exhausted. Resume with a new budget.")
        if budget.min_interval_seconds and budget.last_start is not None:
            wait = budget.last_start + budget.min_interval_seconds - perf_counter()
            if wait > 0:
                await asyncio.sleep(wait)
        budget.consume()
        budget.retries += int(attempt > 0)
        started = perf_counter()
        budget.last_start = started
        delay = 2 ** attempt
        succeeded = False
        try:
            async with asyncio.timeout(TIMEOUT_SECONDS):
                result = await send()
            succeeded = True
            return result
        except errors.APIError as error:
            if error.code not in TRANSIENT_CODES:
                raise GeminiRequestError(f"Gemini rejected the {operation} request.") from None
            delay = max(delay, retry_after(error))
        except (TimeoutError, httpx2.TimeoutException, httpx2.NetworkError, httpx2.RemoteProtocolError):
            pass
        except (httpx2.RequestError, OSError, ValueError):
            raise GeminiRequestError("Gemini transport or SDK failure.") from None
        finally:
            budget.failed_attempts += int(not succeeded)
            budget.latency_ms.append(round((perf_counter() - started) * 1000))
        if attempt + 1 == MAX_ATTEMPTS or delay > MAX_RETRY_WAIT:
            raise GeminiRequestError("Gemini remained unavailable or rate-limited. Resume later.")
        if budget.remaining <= 0:
            raise BudgetExhausted("The request budget was exhausted. Resume with a new budget.")
        await asyncio.sleep(delay)
    raise AssertionError("Unreachable retry state")


async def embed(
    models, prompt: str, budget: RequestBudget, *, on_tokens: Callable[[int | None], None] | None = None,
) -> list[float]:
    check_input_size(prompt)
    try:
        result = await gemini_request(
            lambda: models.embed_content(
                model=MODEL, contents=prompt,
                config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIMENSIONS),
            ),
            budget, operation="embedding",
        )
    except GeminiRequestError as error:
        raise EmbeddingError(str(error)) from None
    if not result.embeddings or len(result.embeddings) != 1:
        raise EmbeddingError("Expected one embedding for one input.")
    embedding = result.embeddings[0]
    if on_tokens is not None:
        on_tokens(embedding.statistics.token_count if embedding.statistics else None)
    if embedding.statistics and embedding.statistics.truncated:
        raise EmbeddingError("Gemini truncated the embedding input.")
    return validate_vector(embedding.values or [])


def check_input_size(prompt: str) -> None:
    if len(prompt.encode("utf-8")) > MAX_INPUT_BYTES:
        raise EmbeddingError("A document or query exceeds the embedding input byte limit.")


def built_in_fixture(corpus_id: str) -> Corpus:
    if not re.fullmatch(r"fixture-[a-z0-9_-]{0,72}", corpus_id):
        raise ArtifactError("The built-in fixture requires a fixture- corpus ID.")
    bundle = fixture_artifacts()
    return to_rows(corpus_id, "integration_fixture", FIXTURE_DATASET, bundle, check_manifest(bundle), None)


def verify_corpus(cursor, corpus: Corpus, *, lock: bool = False) -> None:
    corpus_id = corpus.corpus[0]
    query = read_query("corpora", CORPUS_COLUMNS)
    if lock:
        query += sql.SQL(" FOR UPDATE")
    cursor.execute(query, (corpus_id,))
    if (
        cursor.fetchone() != corpus.corpus
        or count_conflicts(cursor, "documents", DOCUMENT_COLUMNS, corpus_id, corpus.documents)
        or count_conflicts(cursor, "chunks", CHUNK_COLUMNS, corpus_id, corpus.chunks)
    ):
        raise EmbeddingError("Stored corpus differs from the locally verified corpus or is missing.")


def embedding_state_query() -> sql.SQL:
    # Pgvector enforces finite components and the column's dimensionality.
    return sql.SQL("""
        CASE
            WHEN embedding IS NULL THEN 'missing'
            WHEN embedding_model = %s AND embedding_config = %s
                AND embedded_content_sha256 = content_sha256
                AND extensions.vector_norm(embedding) > 0 THEN 'valid'
            ELSE 'stale'
        END
        """)


@dataclass
class RunCounts:
    valid: int = 0
    stale: int = 0
    missing: int = 0
    stored: int = 0


async def embed_corpus(connection, corpus: Corpus, models, budget: RequestBudget, counts: RunCounts) -> None:
    """Use a corpus produced by the validated production or built-in fixture adapter."""
    corpus_id = corpus.corpus[0]
    if corpus.corpus[1] == "integration_fixture" and corpus != built_in_fixture(corpus_id):
        raise EmbeddingError("The fixture must exactly match the built-in synthetic source.")
    documents = {row[1]: row for row in corpus.documents}
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        set_limits(cursor)
        verify_corpus(cursor, corpus)
        cursor.execute(
            sql.SQL("SELECT chunk_id, ") + embedding_state_query()
            + sql.SQL(" FROM veriscope.chunks WHERE corpus_id = %s"),
            (MODEL, Jsonb(DOCUMENT_CONFIG), corpus_id),
        )
        states = dict(cursor.fetchall())
    pending = []
    for chunk in sorted(corpus.chunks, key=lambda row: row[1]):
        state = states[chunk[1]]
        if state == "valid":
            counts.valid += 1
            continue
        if state == "stale":
            counts.stale += 1
        else:
            counts.missing += 1
        document = documents[chunk[2]]
        prompt = DOCUMENT_TEMPLATE.format(title=document[4], content=chunk[4])
        check_input_size(prompt)
        pending.append((chunk, document, prompt))
    if models is None:
        return
    for chunk, document, prompt in pending:
        with connection.transaction(), connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ WRITE")
            set_limits(cursor)
            lock_input(cursor, corpus, document, chunk)
            cursor.execute(
                sql.SQL("SELECT ") + embedding_state_query()
                + sql.SQL(" FROM veriscope.chunks WHERE corpus_id = %s AND chunk_id = %s"),
                (MODEL, Jsonb(DOCUMENT_CONFIG), corpus_id, chunk[1]),
            )
            if cursor.fetchone() == ("valid",):
                counts.valid += 1
                continue
            vector = await embed(models, prompt, budget)
            store_embedding(cursor, corpus_id, chunk[1], vector)
        counts.stored += 1


def store_embedding(cursor, corpus_id: str, chunk_id: str, vector: list[float]) -> None:
    cursor.execute("""
        UPDATE veriscope.chunks
        SET embedding = %s::extensions.vector, embedding_model = %s,
            embedding_config = %s, embedded_content_sha256 = content_sha256
        WHERE corpus_id = %s AND chunk_id = %s
        """, (json.dumps(vector), MODEL, Jsonb(DOCUMENT_CONFIG), corpus_id, chunk_id))
    if cursor.rowcount != 1:
        raise EmbeddingError("Expected to update one verified chunk.")


def lock_input(cursor, corpus: Corpus, document: tuple, chunk: tuple) -> None:
    # Hold the verified rights and exact text stable through submission and commit.
    cursor.execute(read_query("corpora", CORPUS_COLUMNS) + sql.SQL(" FOR SHARE"), (corpus.corpus[0],))
    if cursor.fetchone() != corpus.corpus:
        raise EmbeddingError("Stored corpus metadata changed during embedding.")
    cursor.execute(
        read_query("documents", DOCUMENT_COLUMNS) + sql.SQL(" AND document_id = %s FOR SHARE"),
        (document[0], document[1]),
    )
    if cursor.fetchone() != document:
        raise EmbeddingError("Stored document or permissions changed during embedding.")
    cursor.execute(
        read_query("chunks", CHUNK_COLUMNS) + sql.SQL(" AND chunk_id = %s FOR UPDATE"),
        (chunk[0], chunk[1]),
    )
    if cursor.fetchone() != chunk:
        raise EmbeddingError("Stored chunk changed during embedding.")


def connection_config(project_ref: str) -> dict:
    parameters = owner_connection_parameters(project_ref)
    ca = os.environ.get("PGSSLROOTCERT")
    if parameters["sslmode"] != "verify-full" or not ca or not Path(ca).is_file():
        raise ConfigurationError("Embedding requires sslmode=verify-full and the dashboard CA in PGSSLROOTCERT.")
    return {**parameters, "sslrootcert": ca}


def read_api_key() -> str:
    name = "GEMINI_API_KEY"
    key = os.environ[name] if name in os.environ else read_env_file(ENV_FILE, name)
    if not key or any(not 33 <= ord(char) <= 126 for char in key):
        raise ConfigurationError("Set GEMINI_API_KEY in the environment or ignored root .env.")
    return key


def open_database(parameters: dict):
    connection = psycopg.connect(**parameters)
    try:
        establish_tls(connection)
    except BaseException:
        connection.close()
        raise
    return closing(connection)


def verify_ranked_fixture(connection, corpus_id: str, query_vector: list[float]) -> list[dict]:
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        set_limits(cursor)
        cursor.execute("""
            SELECT chunk_ordinal, embedding::text,
                   embedding OPERATOR(extensions.<=>) %s::extensions.vector AS distance
            FROM veriscope.chunks
            WHERE corpus_id = %s AND embedding_model = %s AND embedding_config = %s
              AND embedded_content_sha256 = content_sha256
            ORDER BY distance, chunk_ordinal
            """, (json.dumps(query_vector), corpus_id, MODEL, Jsonb(DOCUMENT_CONFIG)))
        rows = cursor.fetchall()
        if sorted(row[0] for row in rows) != [0, 1, 2] or rows[0][0] != 1:
            raise EmbeddingError("The synthetic cosine ranking did not return the expected passages.")
        for _, vector, distance in rows:
            validate_vector(json.loads(vector))
            if not math.isfinite(distance) or not 0 <= distance <= 2:
                raise EmbeddingError("The synthetic cosine distance was invalid.")
        cursor.execute("SELECT count(*) FROM veriscope.production_chunks WHERE corpus_id = %s", (corpus_id,))
        if cursor.fetchone() != (0,):
            raise EmbeddingError("A fixture appeared in the production view.")
    return [{"ordinal": ordinal, "cosine_similarity": round(1 - distance, 6)} for ordinal, _, distance in rows]


def cleanup_fixture(parameters: dict, corpus: Corpus) -> None:
    corpus_id = corpus.corpus[0]
    with open_database(parameters) as connection, connection.transaction(), connection.cursor() as cursor:
        set_limits(cursor)
        cursor.execute(read_query("corpora", CORPUS_COLUMNS) + sql.SQL(" FOR UPDATE"), (corpus_id,))
        if cursor.fetchone() is not None:
            for table, columns in (("documents", DOCUMENT_COLUMNS), ("chunks", CHUNK_COLUMNS)):
                cursor.execute(read_query(table, columns) + sql.SQL(" FOR UPDATE"), (corpus_id,))
            verify_corpus(cursor, corpus)
            for table, count in reversed(tuple(corpus.counts.items())):
                query = sql.SQL("DELETE FROM {} WHERE corpus_id = %s").format(sql.Identifier("veriscope", table))
                cursor.execute(query, (corpus_id,))
                if cursor.rowcount != count:
                    raise EmbeddingError("Fixture cleanup found unexpected records and rolled back.")
    with open_database(parameters) as connection, connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        set_limits(cursor)
        for table in corpus.counts:
            cursor.execute(
                sql.SQL("SELECT 1 FROM {} WHERE corpus_id = %s").format(sql.Identifier("veriscope", table)),
                (corpus_id,),
            )
            if cursor.fetchone() is not None:
                raise EmbeddingError("Fixture cleanup could not be confirmed.")


async def verify_live(parameters: dict, models, budget: RequestBudget, counts: RunCounts, report: dict) -> None:
    corpus = built_in_fixture(f"fixture-embedding-{uuid4().hex}")
    corpus_id = corpus.corpus[0]
    report["fixture_id"] = corpus_id
    created = False
    try:
        with open_database(parameters) as connection:
            with connection.transaction(), connection.cursor() as cursor:
                set_limits(cursor)
                verify_schema(cursor)
                if persist_rows(cursor, corpus) != "inserted":
                    raise EmbeddingError("Live verification requires a fresh fixture identifier.")
                created = True
            await embed_corpus(connection, corpus, models, budget, counts)
        with open_database(parameters) as connection:
            rerun = RunCounts()
            previous_attempts = budget.attempts
            await embed_corpus(connection, corpus, models, budget, rerun)
            if counts.stored != 3 or rerun.valid != 3 or rerun.stored or budget.attempts != previous_attempts:
                raise EmbeddingError("The synthetic rerun failed to skip all valid embeddings.")
            report["rerun_skipped"] = rerun.valid
            query = await embed(
                models, QUERY_TEMPLATE.format(content="Find the passage about the orthogonal direction."), budget,
            )
            report["cosine_ranking"] = verify_ranked_fixture(connection, corpus_id, query)
            report["verified_dimensions"] = EMBEDDING_DIMENSIONS
            report["production_view_fixture_rows"] = 0
    finally:
        if created:
            cleanup_fixture(parameters, corpus)
            report["cleanup_confirmed"] = True


async def run(args, parameters: dict, budget: RequestBudget, counts: RunCounts, report: dict) -> None:
    if args.command == "verify":
        with genai.Client(api_key=read_api_key(), vertexai=False, http_options=gemini_http_options()) as client:
            async with client.aio as async_client:
                await verify_live(parameters, async_client.models, budget, counts, report)
        return
    if args.synthetic_fixture:
        if args.input or args.cache or args.rights:
            raise ArtifactError("Fixture mode accepts only the built-in synthetic artifact.")
        corpus = built_in_fixture(args.corpus_id)
    else:
        if not args.input:
            raise ArtifactError("Production embedding requires the original verified corpus artifacts.")
        corpus = load_corpus(args.input, args.corpus_id, "production_eligible", cache=args.cache, rights=args.rights)
    with open_database(parameters) as connection:
        if args.dry_run:
            await embed_corpus(connection, corpus, None, budget, counts)
            return
        with genai.Client(api_key=read_api_key(), vertexai=False, http_options=gemini_http_options()) as client:
            async with client.aio as async_client:
                await embed_corpus(connection, corpus, async_client.models, budget, counts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-ref", required=True, help="Expected Supabase dashboard project reference")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify", help="Run the bounded live test with original synthetic text")
    index = commands.add_parser("embed", help="Generate missing or stale vectors for one stored corpus")
    index.add_argument("--corpus-id", required=True)
    index.add_argument("--input", type=Path)
    index.add_argument("--cache", type=Path)
    index.add_argument("--rights", type=Path)
    index.add_argument("--synthetic-fixture", action="store_true")
    index.add_argument("--dry-run", action="store_true")
    index.add_argument("--request-budget", type=int, default=20, choices=range(1, 101), metavar="1..100")
    index.add_argument("--min-request-interval-ms", type=int, default=0, metavar="0..5000")
    args = parser.parse_args(argv)
    if args.command == "verify":
        budget = RequestBudget(LIVE_BUDGET)
    else:
        if not 0 <= args.min_request_interval_ms <= 5000:
            parser.error("--min-request-interval-ms must be between 0 and 5000")
        budget = RequestBudget(args.request_budget, min_interval_seconds=args.min_request_interval_ms / 1000)
    counts = RunCounts()
    report = {}
    exit_code = 0
    try:
        asyncio.run(run(args, connection_config(args.project_ref), budget, counts, report))
        report["status"] = "verified" if args.command == "verify" else "dry_run" if args.dry_run else "complete"
    except BudgetExhausted as error:
        report.update(status="budget_exhausted", detail=str(error))
        exit_code = 1
    except (ArtifactError, ConfigurationError, EmbeddingError) as error:
        report.update(status="failed", detail=str(error))
        exit_code = 1
    except Exception:
        report.update(status="failed", detail="Embedding operation failed. Check connectivity, schema and local inputs.")
        exit_code = 1
    print(json.dumps({
        **report, **vars(counts), "api_requests": budget.attempts, "embedding_inputs": budget.attempts,
        "request_latency_ms": budget.latency_ms,
    }), file=sys.stderr if exit_code else sys.stdout)
    return exit_code


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
