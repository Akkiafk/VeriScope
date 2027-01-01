"""Validate and persist immutable, rights-gated corpus artifacts."""

import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from itertools import batched
import json
import logging
from pathlib import Path
import re
import stat
import sys
import tarfile

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from pipeline import notes_ingest as notes
from pipeline import qasper_ingest as ingest
from pipeline.qasper_source import Paper, QasperError, Section, load_dataset, load_json
from pipeline.supabase_diagnostic import ConfigurationError, connection_parameters


PURPOSES = ("integration_fixture", "production_eligible")
FIXTURE_DATASET = "veriscope-synthetic"
FIXTURE_VERSION = "1"
ARTIFACT_FILES = ("manifest.json", "rights.json", "retrieval/chunks.jsonl")
MAX_CHUNKS = 20_000
MAX_CHUNKS_BYTES = 32 * 1024 * 1024
MAX_METADATA_BYTES = 4 * 1024 * 1024
BATCH_SIZE = 200

CORPUS_COLUMNS = (
    "corpus_id", "purpose", "dataset_name", "dataset_version", "manifest_sha256",
    "artifact_schema_version", "chunker_version", "target_words", "overlap_words", "provenance",
)
DOCUMENT_COLUMNS = (
    "corpus_id", "document_id", "purpose", "source_id", "title", "authors", "source_url",
    "source_version", "source_sha256", "evaluation_split", "license_id", "license_url",
    "attribution", "rights_status", "rights_verified_on", "public_excerpts_approved",
    "gemini_processing_approved", "supabase_storage_approved",
)
CHUNK_COLUMNS = (
    "corpus_id", "chunk_id", "document_id", "chunk_ordinal", "text", "part", "section_index",
    "section_heading", "paragraph_spans", "word_count", "content_sha256",
)


class ArtifactError(ValueError):
    """A rejected bundle with a fixed, safe diagnostic."""


class StorageError(RuntimeError):
    """A database failure with a fixed, safe diagnostic."""


class CorpusConflict(Exception):
    def __init__(self, counts: dict[str, int]):
        self.counts = counts


@dataclass(frozen=True)
class Corpus:
    corpus: tuple
    documents: tuple[tuple, ...]
    chunks: tuple[tuple, ...]

    @property
    def counts(self) -> dict[str, int]:
        return {"corpora": 1, "documents": len(self.documents), "chunks": len(self.chunks)}


def fixture_artifacts() -> dict[str, bytes]:
    """Build the only fixture accepted by the loader from original synthetic text."""
    paper = Paper(
        "synthetic-probe", "synthetic", "Synthetic vector probe", "The reference direction.",
        (Section("Directions", ("The orthogonal direction.", "The opposite direction.")),),
    )
    rights = {
        "paper_id": paper.paper_id, "split": paper.split, "status": "synthetic", "title": paper.title,
        "authors": ["VeriScope fixture"], "source_version": "1",
        "source_url": "urn:veriscope:synthetic:probe:1", "source_sha256": ingest.source_digest(paper),
        "license_id": "synthetic", "license_url": None, "verified_on": None,
        "approved_uses": {"public_excerpts": False, "gemini_processing": False, "supabase_storage": True},
        "attribution": "Original VeriScope integration fixture.",
    }
    config = ingest.ChunkConfig(target_words=3, overlap_words=0)
    artifacts, _ = ingest.corpus_artifacts(
        list(ingest.chunk_paper(paper, rights, config, dataset_version=FIXTURE_VERSION)),
        [rights],
        {
            "dataset_version": FIXTURE_VERSION, "archives_sha256": {},
            "chunker": {"version": ingest.CHUNKER_VERSION, "target_words": 3, "overlap_words": 0},
            "selected_paper_ids": {"synthetic": [paper.paper_id]},
        },
    )
    return artifacts


def read_file(path: Path, limit: int) -> bytes:
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ArtifactError("Input files must be regular files.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ArtifactError("An artifact exceeds the byte limit.")
    return data


def read_bundle(path: Path) -> dict[str, bytes]:
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise ArtifactError("The corpus must be a real directory.")
    if {entry.name for entry in path.iterdir()} != {"manifest.json", "rights.json", "retrieval"}:
        raise ArtifactError("Expected exactly manifest.json, rights.json and retrieval/chunks.jsonl.")
    retrieval = path / "retrieval"
    if not stat.S_ISDIR(retrieval.lstat().st_mode) or {entry.name for entry in retrieval.iterdir()} != {"chunks.jsonl"}:
        raise ArtifactError("The retrieval directory must contain only chunks.jsonl.")
    return {
        name: read_file(path / name, MAX_CHUNKS_BYTES if name.endswith(".jsonl") else MAX_METADATA_BYTES)
        for name in ARTIFACT_FILES
    }


def check_manifest(bundle: dict[str, bytes]) -> dict:
    manifest = load_json(BytesIO(bundle["manifest.json"]))
    if not isinstance(manifest, dict) or type(manifest.get("schema_version")) is not int:
        raise ArtifactError("Invalid corpus manifest.")
    if manifest["schema_version"] != ingest.CORPUS_SCHEMA:
        raise ArtifactError("Unsupported corpus manifest schema.")
    declared = manifest.get("artifacts")
    actual = {
        name: {"bytes": len(data), "sha256": ingest.digest(data)}
        for name, data in bundle.items() if name != "manifest.json"
    }
    if declared != actual:
        raise ArtifactError("Manifest file sizes or SHA-256 hashes do not match.")
    count = bundle["retrieval/chunks.jsonl"].count(b"\n")
    if type(manifest.get("chunk_count")) is not int or not 1 <= count <= MAX_CHUNKS or count != manifest["chunk_count"]:
        raise ArtifactError("Invalid manifest chunk count or chunk limit exceeded.")
    return manifest


def replay_qasper(manifest: dict, cache: Path, clearance: bytes) -> dict[str, bytes]:
    chunker = manifest.get("chunker")
    per_split = manifest.get("limit_per_split")
    if (
        manifest.get("dataset_version") != ingest.VERSION or not isinstance(chunker, dict)
        or chunker.get("version") != ingest.CHUNKER_VERSION
        or type(chunker.get("target_words")) is not int or type(chunker.get("overlap_words")) is not int
        or type(per_split) is not int or not 1 <= per_split <= MAX_CHUNKS
        or not 0 <= chunker["overlap_words"] < chunker["target_words"] <= 2_147_483_647
    ):
        raise ArtifactError("Expected supported QASPER release, selection limit and chunk configuration.")
    config = ingest.ChunkConfig(chunker["target_words"], chunker["overlap_words"])
    try:
        owner_rights = load_json(BytesIO(clearance))
        dataset = load_dataset(cache)
        artifacts, _ = ingest.build_artifacts(
            dataset, owner_rights, config, per_split, max_chunks=MAX_CHUNKS, max_chunk_bytes=MAX_CHUNKS_BYTES,
        )
    except (OSError, EOFError, tarfile.TarError, RecursionError, ValueError):
        raise ArtifactError("Pinned source or original owner-reviewed clearance could not be validated locally.") from None
    return artifacts


def storage_text(value: str | None) -> str | None:
    if value is not None and "\0" in value:
        raise ArtifactError("Corpus text contains a character PostgreSQL cannot store.")
    return value


def to_rows(
    corpus_id: str, purpose: str, dataset_name: str, bundle: dict[str, bytes], manifest: dict,
    clearance_sha256: str | None,
) -> Corpus:
    chunker = manifest["chunker"]
    provenance = {
        "archives_sha256": manifest["archives_sha256"],
        "artifact_files": manifest["artifacts"],
        "selected_paper_ids": manifest["selected_paper_ids"],
    }
    if dataset_name == notes.SOURCE_KIND:
        provenance.update(
            source_manifest_sha256=manifest["source_manifest_sha256"],
            owner_clearance_sha256=clearance_sha256,
        )
    elif clearance_sha256 is not None:
        provenance.update(
            selection_seed=manifest["selection_seed"], limit_per_split=manifest["limit_per_split"],
            owner_clearance_sha256=clearance_sha256,
        )
    corpus = (
        corpus_id, purpose, dataset_name, manifest["dataset_version"], ingest.digest(bundle["manifest.json"]),
        manifest["schema_version"], chunker["version"], chunker["target_words"], chunker["overlap_words"], provenance,
    )
    documents = []
    for doc in load_json(BytesIO(bundle["rights.json"]))["papers"]:
        uses = doc["approved_uses"]
        documents.append((
            corpus_id, doc["paper_id"], purpose, doc["paper_id"], storage_text(doc["title"]),
            [storage_text(author) for author in doc["authors"]], doc["source_url"], doc["source_version"],
            doc["source_sha256"], doc["split"] if dataset_name == "qasper" else None,
            doc["license_id"], doc["license_url"],
            storage_text(doc["attribution"]), doc["status"],
            date.fromisoformat(doc["verified_on"]) if doc["verified_on"] else None,
            *(uses[use] for use in ingest.CLEARED_USES),
        ))
    ordinals = dict.fromkeys((doc[1] for doc in documents), 0)
    chunks = []
    for line in BytesIO(bundle["retrieval/chunks.jsonl"]):
        chunk = load_json(BytesIO(line))
        document_id = chunk["paper_id"]
        chunks.append((
            corpus_id, chunk["chunk_id"], document_id, ordinals[document_id], storage_text(chunk["text"]),
            chunk["part"], chunk["section_index"], storage_text(chunk["section_heading"]),
            chunk["paragraph_spans"], chunk["word_count"], ingest.digest(chunk["text"].encode("utf-8")),
        ))
        ordinals[document_id] += 1
    return Corpus(corpus, tuple(documents), tuple(chunks))


def validated_bundle(path: Path) -> tuple[dict[str, bytes], dict]:
    try:
        bundle = read_bundle(path)
        manifest = check_manifest(bundle)
    except ArtifactError:
        raise
    except (OSError, QasperError):
        raise ArtifactError("Cannot read or parse the corpus artifacts.") from None
    return bundle, manifest


def load_corpus(
    path: Path, corpus_id: str, purpose: str, *, cache: Path | None = None, rights: Path | None = None,
) -> Corpus:
    if purpose not in PURPOSES or re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", corpus_id) is None:
        raise ArtifactError("Invalid corpus identifier or purpose.")
    is_fixture = purpose == "integration_fixture"
    if is_fixture != corpus_id.startswith("fixture-"):
        raise ArtifactError("The fixture- prefix is reserved for integration fixtures.")
    if is_fixture:
        if cache is not None or rights is not None:
            raise ArtifactError("Integration fixtures use the built-in synthetic source.")
        bundle, manifest = validated_bundle(path)
        if bundle != fixture_artifacts():
            raise ArtifactError("Artifacts do not match the approved source replay.")
        return to_rows(corpus_id, purpose, FIXTURE_DATASET, bundle, manifest, None)

    if cache is None or rights is None:
        raise ArtifactError("Production validation requires --cache and the original owner-reviewed --rights file.")
    bundle, manifest = validated_bundle(path)
    # Read once so replay and provenance are bound to the same clearance bytes.
    try:
        clearance = read_file(rights, MAX_METADATA_BYTES)
    except OSError:
        raise ArtifactError("Cannot read the original owner-reviewed clearance file.") from None
    # Compare the complete normalized output. This verifies selection, rights,
    # stable IDs, metadata, splits, chunk text and its exact source spans together.
    dataset_name = "qasper"
    if manifest.get("source_kind") == notes.SOURCE_KIND:
        if corpus_id != notes.CORPUS_ID or manifest.get("validation_status") != "approved-source-replay":
            raise ArtifactError("Expected the approved notes v1 bundle and corpus ID.")
        try:
            replay, _ = notes.build_preview(cache / "source-manifest.json", authorization=clearance)
        except (OSError, ValueError):
            raise ArtifactError("Reviewed notes source or recorded owner authorization could not be verified.") from None
        dataset_name = notes.SOURCE_KIND
    else:
        replay = replay_qasper(manifest, cache, clearance)
    if bundle != replay:
        raise ArtifactError("Artifacts do not match the approved source replay.")
    return to_rows(corpus_id, purpose, dataset_name, bundle, manifest, ingest.digest(clearance))


def establish_tls(connection: psycopg.Connection) -> None:
    if not connection.pgconn.ssl_in_use:
        raise StorageError("The database connection did not negotiate TLS.")


def set_limits(cursor: psycopg.Cursor) -> None:
    cursor.execute("SET LOCAL search_path = pg_catalog")
    cursor.execute("SET LOCAL lock_timeout = '5s'")
    cursor.execute("SET LOCAL statement_timeout = '15s'")
    cursor.execute("SET LOCAL transaction_timeout = '120s'")
    cursor.execute("SET LOCAL client_min_messages = error")


def insert_query(table: str, columns: tuple[str, ...]) -> sql.Composed:
    return sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier("veriscope", table), sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
    )


def bound_values(columns: tuple[str, ...], row: tuple) -> tuple:
    return tuple(
        Jsonb(value) if column in {"provenance", "paragraph_spans"} else value
        for column, value in zip(columns, row, strict=True)
    )


def insert_batch(cursor: psycopg.Cursor, table: str, columns: tuple[str, ...], rows: tuple[tuple, ...]) -> None:
    query = insert_query(table, columns)
    for batch in batched(rows, BATCH_SIZE):
        cursor.executemany(query, [bound_values(columns, row) for row in batch])


def read_query(table: str, columns: tuple[str, ...]) -> sql.Composed:
    return sql.SQL("SELECT {} FROM {} WHERE corpus_id = %s").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier("veriscope", table),
    )


def count_conflicts(cursor: psycopg.Cursor, table: str, columns: tuple[str, ...], corpus_id: str, rows: tuple) -> int:
    cursor.execute(read_query(table, columns), (corpus_id,))
    expected = {row[1]: row for row in rows}
    differences = sum(expected.pop(row[1], None) != row for row in cursor)
    return differences + len(expected)


def persist_rows(cursor: psycopg.Cursor, corpus: Corpus) -> str:
    """Run within the caller's transaction. The loader only inserts immutable rows."""
    corpus_id = corpus.corpus[0]
    cursor.execute(
        insert_query("corpora", CORPUS_COLUMNS) + sql.SQL(" ON CONFLICT (corpus_id) DO NOTHING RETURNING corpus_id"),
        bound_values(CORPUS_COLUMNS, corpus.corpus),
    )
    if cursor.fetchone() is not None:
        insert_batch(cursor, "documents", DOCUMENT_COLUMNS, corpus.documents)
        insert_batch(cursor, "chunks", CHUNK_COLUMNS, corpus.chunks)
        return "inserted"

    # At READ COMMITTED this statement also sees an identical concurrent loader
    # after its insert finishes. Lock this corpus while comparing the child rows.
    cursor.execute(read_query("corpora", CORPUS_COLUMNS) + sql.SQL(" FOR UPDATE"), (corpus_id,))
    if cursor.fetchone() != corpus.corpus:
        raise CorpusConflict({"corpora": 1})
    conflicts = {
        "documents": count_conflicts(cursor, "documents", DOCUMENT_COLUMNS, corpus_id, corpus.documents),
        "chunks": count_conflicts(cursor, "chunks", CHUNK_COLUMNS, corpus_id, corpus.chunks),
    }
    if any(conflicts.values()):
        raise CorpusConflict(conflicts)
    return "unchanged"


def persist(parameters: dict[str, str], corpus: Corpus) -> str:
    with closing(psycopg.connect(**parameters)) as connection:
        establish_tls(connection)
        with connection.transaction(), connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ WRITE")
            set_limits(cursor)
            result = persist_rows(cursor, corpus)
    return result


def report_error(error: Exception) -> int:
    if isinstance(error, ArtifactError):
        print(json.dumps({"status": "rejected", "rejected_bundles": 1, "detail": str(error)}), file=sys.stderr)
        return 2
    if isinstance(error, ConfigurationError):
        print(f"Corpus FAIL | {error}", file=sys.stderr)
        return 2
    if isinstance(error, CorpusConflict):
        print(json.dumps({"status": "conflict", "conflicting": error.counts}), file=sys.stderr)
        return 3
    if isinstance(error, StorageError):
        detail = str(error)
    elif isinstance(error, (psycopg.errors.QueryCanceled, psycopg.errors.LockNotAvailable)):
        detail = "The database operation timed out or was canceled."
    elif isinstance(error, psycopg.errors.InsufficientPrivilege):
        detail = "The database role lacks permission for the operation."
    elif isinstance(error, psycopg.OperationalError):
        detail = "Database connection failed or was interrupted. An identical retry can confirm persistence."
    else:
        detail = "The operation failed. Check the database schema and local inputs."
    print(f"Corpus FAIL | {detail}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fixture = commands.add_parser("fixture", help="Build the original synthetic integration fixture offline")
    fixture.add_argument("--output", type=Path, required=True)
    load = commands.add_parser("load", help="Validate or persist a normalized corpus")
    load.add_argument("--input", type=Path, required=True)
    load.add_argument("--corpus-id", required=True)
    load.add_argument("--purpose", choices=PURPOSES, required=True)
    load.add_argument("--cache", type=Path)
    load.add_argument("--rights", type=Path)
    load.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "fixture":
            artifacts = fixture_artifacts()
            ingest.write_artifacts(args.output, artifacts)
            result = {"status": "fixture_ready", "manifest_sha256": ingest.digest(artifacts["manifest.json"])}
        else:
            corpus = load_corpus(args.input, args.corpus_id, args.purpose, cache=args.cache, rights=args.rights)
            status = "validated" if args.dry_run else persist(connection_parameters(), corpus)
            result = {"status": status, status: corpus.counts}
    except Exception as error:
        return report_error(error)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
