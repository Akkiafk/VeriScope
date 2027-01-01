"""Build local artifacts for the original VeriScope technical notes."""

import argparse
from io import BytesIO
from pathlib import Path
import re
import stat
import sys
import unicodedata

from pipeline.qasper_ingest import (
    CHUNKER_VERSION, CLEARED_USES, WORD, ChunkConfig, chunk_paper, corpus_artifacts, digest,
    json_bytes, source_digest, write_artifacts,
)
from pipeline.qasper_source import Paper, QasperError, Section, load_json


SOURCE_KIND = "veriscope-technical-notes"
CORPUS_ID = f"{SOURCE_KIND}-v1"
SOURCE_VERSION = "1.0.0"
DOCUMENT_ID = re.compile(r"[a-z][a-z0-9-]{0,63}")
HEADER = "Original VeriScope technical note.\n\n"
CONFIG = ChunkConfig(target_words=200, overlap_words=35)
NO_APPROVALS = dict.fromkeys(CLEARED_USES, False)
MAX_SOURCE_BYTES = 65_536
MAX_DOCUMENTS = 20
MAX_CHUNKS = 50
APPROVAL_SHA256 = "0c0015a7807ca3a3cf84069f2ba4ab6d8a516fdd13ce80b955b8959992a50485"
REPOSITORY_URL = "https://github.com/Akkiafk/VeriScope/blob"
SOURCE_PATH = f"corpora/{SOURCE_KIND}"


def read_source(path: Path) -> bytes:
    if not stat.S_ISREG(path.lstat().st_mode):
        raise QasperError("Note sources and the manifest must be regular files")
    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise QasperError("A note source or manifest exceeds the byte limit")
    return data


def parse_note(data: bytes, document_id: str, title: str) -> Paper:
    text = data.decode("utf-8").replace("\r\n", "\n")
    if any(unicodedata.category(char) == "Cc" and char not in "\n\t" for char in text):
        raise QasperError("Note text contains an invalid control character")
    opening = f"# {title}\n\n{HEADER}"
    if not text.startswith(opening):
        raise QasperError("Expected the exact manifest title and original-note marker")
    prefix, *parts = re.split(r"^## ([^\n]+)\n", text[len(opening):], flags=re.MULTILINE)
    if prefix.strip() or not parts:
        raise QasperError("Expected note prose under level-two section headings")

    sections = []
    headings = set()
    for raw_heading, body in zip(parts[::2], parts[1::2], strict=True):
        heading = " ".join(raw_heading.split())
        heading_key = heading.casefold()
        if not heading or heading_key in headings:
            raise QasperError("Note section headings must be nonempty and unique")
        if any(line.lstrip().startswith("#") for line in body.splitlines()):
            raise QasperError("Only level-two section headings are supported in technical notes")
        paragraphs = tuple(" ".join(block.split()) for block in re.split(r"\n[ \t]*\n", body.strip()))
        if not all(paragraphs):
            raise QasperError("Each note section requires prose")
        sections.append(Section(heading, paragraphs))
        headings.add(heading_key)
    # This internal partition groups the notes. It has no evaluation labels or splits.
    return Paper(document_id, "technical-notes", title, "", tuple(sections))


def rights_record(paper: Paper, approval: dict | None) -> dict:
    record = {
        "paper_id": paper.paper_id,
        "split": paper.split,
        "status": "unresolved",
        "title": paper.title,
        "authors": ["VeriScope"],
        "source_version": SOURCE_VERSION,
        "source_url": f"urn:veriscope:technical-notes:{paper.paper_id}:{SOURCE_VERSION}",
        "source_sha256": source_digest(paper),
        "license_id": "pending-owner-review",
        "license_url": None,
        "verified_on": None,
        "approved_uses": NO_APPROVALS.copy(),
        "attribution": "VeriScope technical notes, original project material, version 1.0.0.",
    }
    if approval is not None:
        record.update(
            status="cleared",
            source_url=f"{REPOSITORY_URL}/{approval['source_commit']}/{SOURCE_PATH}/{paper.paper_id}.md",
            license_id="veriscope-owner-authorization-v1",
            license_url=f"{REPOSITORY_URL}/main/{SOURCE_PATH}/owner-authorization.json",
            verified_on=approval["authorized_on"],
            approved_uses={use: approval["authorized_uses"][use]["approved"] for use in CLEARED_USES},
        )
    return record


def reviewed_approval(receipt: bytes, manifest_sha256: str) -> dict:
    if digest(receipt) != APPROVAL_SHA256:
        raise QasperError("Expected the recorded owner authorization for notes v1")
    approval = load_json(BytesIO(receipt))
    if approval["source_manifest_sha256"] != manifest_sha256:
        raise QasperError("The source manifest differs from the owner-reviewed version")
    return approval


def build_preview(manifest_path: Path, *, authorization: bytes | None = None) -> tuple[dict[str, bytes], dict]:
    manifest_bytes = read_source(manifest_path)
    manifest_sha256 = digest(manifest_bytes)
    approval = reviewed_approval(authorization, manifest_sha256) if authorization is not None else None
    manifest = load_json(BytesIO(manifest_bytes))
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("schema_version")) is not int
        or manifest["schema_version"] != 1
        or manifest.get("source_kind") != SOURCE_KIND
        or manifest.get("corpus_id") != CORPUS_ID
        or manifest.get("source_version") != SOURCE_VERSION
        or manifest.get("status") != "unresolved"
        or manifest.get("approved_uses") != NO_APPROVALS
        or any(value is not False for value in manifest["approved_uses"].values())
    ):
        raise QasperError("Expected an unresolved technical notes manifest with all approvals explicitly false")
    entries = manifest.get("documents")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_DOCUMENTS:
        raise QasperError("Invalid number of documents in the notes manifest")

    notes = {}
    body_hashes = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"document_id", "title", "file_sha256", "source_sha256"}:
            raise QasperError("Invalid notes document entry")
        document_id, title = entry["document_id"], entry["title"]
        if not isinstance(document_id, str) or not DOCUMENT_ID.fullmatch(document_id) or document_id in notes:
            raise QasperError("Invalid or duplicate note document ID")
        if not isinstance(title, str) or not title.strip() or "\n" in title or title != title.strip():
            raise QasperError("Invalid note title")
        data = read_source(manifest_path.with_name(f"{document_id}.md"))
        if digest(data) != entry["file_sha256"]:
            raise QasperError(f"{document_id}: source file SHA-256 mismatch")
        paper = parse_note(data, document_id, title)
        if source_digest(paper) != entry["source_sha256"]:
            raise QasperError(f"{document_id}: normalized source SHA-256 mismatch")
        body = " ".join(p for section in paper.sections for p in section.paragraphs)
        body_hash = digest(body.encode("utf-8"))
        if body_hash in body_hashes:
            raise QasperError("Duplicate normalized note body")
        body_hashes.add(body_hash)
        notes[document_id] = paper

    chunks, records = [], []
    summaries = {}
    for document_id, paper in sorted(notes.items()):
        record = rights_record(paper, approval)
        passages = list(chunk_paper(paper, record, CONFIG, dataset_version=CORPUS_ID))
        records.append(record)
        chunks.extend(passages)
        summaries[document_id] = {
            "words": sum(len(WORD.findall(p)) for section in paper.sections for p in section.paragraphs),
            "sections": len(paper.sections),
            "chunks": len(passages),
        }
    if len(chunks) > MAX_CHUNKS:
        raise QasperError("The technical notes exceed the portfolio corpus chunk limit")
    if len({chunk["text"] for chunk in chunks}) != len(chunks):
        raise QasperError("Duplicate passage text in the notes corpus")
    return corpus_artifacts(chunks, records, {
        "source_kind": SOURCE_KIND,
        "corpus_id": CORPUS_ID,
        "dataset_version": CORPUS_ID,
        "validation_status": "offline-preview-unresolved" if approval is None else "approved-source-replay",
        "source_manifest_sha256": manifest_sha256,
        **({"owner_clearance_sha256": APPROVAL_SHA256} if approval is not None else {}),
        "archives_sha256": {},
        "chunker": {"version": CHUNKER_VERSION, "target_words": CONFIG.target_words, "overlap_words": CONFIG.overlap_words},
        "selected_paper_ids": {"technical-notes": sorted(notes)},
        "documents": summaries,
    })


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--authorization", type=Path, help="Recorded owner authorization for the exact notes v1")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        authorization = read_source(args.authorization) if args.authorization else None
        artifacts, report = build_preview(args.source_manifest, authorization=authorization)
        write_artifacts(args.output, artifacts)
    except (OSError, UnicodeError, QasperError) as exc:
        print(f"Notes build rejected: {exc}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(json_bytes(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
