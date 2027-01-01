"""Audit local QASPER archives or build a corpus from reviewed rights records."""

import argparse
from bisect import bisect_right
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import re
import stat
from statistics import mean, median
import sys
import tarfile
from tempfile import TemporaryDirectory

from pipeline.qasper_source import (
    Dataset, Paper, QasperError, SEED, SPLIT_FILES, VERSION,
    audit, load_dataset, load_json, select_ids,
)


LICENSES = {
    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC-BY-3.0": "https://creativecommons.org/licenses/by/3.0/",
    "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
}
RIGHTS_SCHEMA = 1
CORPUS_SCHEMA = 1
CHUNKER_VERSION = "section-words-v1"
WORD = re.compile(r"\S+")
CLEARED_USES = ("public_excerpts", "gemini_processing", "supabase_storage")


def json_bytes(value: object) -> bytes:
    try:
        return json.dumps(
            value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8") + b"\n"
    except ValueError:
        raise QasperError("Input contains values that cannot be written as UTF-8 JSON") from None


def digest(content: bytes) -> str:
    return sha256(content).hexdigest()


def source_digest(paper: Paper) -> str:
    return digest(json_bytes(asdict(paper)))


def candidate_report(dataset: Dataset, count: int) -> dict:
    result = audit(dataset)
    result["selection_seed"] = SEED
    result["candidates"] = {
        split: [
            {"paper_id": paper_id, "title": papers[paper_id].title, "source_sha256": source_digest(papers[paper_id])}
            for paper_id in select_ids(papers, count)
        ]
        for split, papers in dataset.papers.items()
    }
    return result


def require_text(entry: dict, key: str, label: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise QasperError(f"{label}: missing or invalid {key}")
    return value


def cleared_rights(dataset: Dataset, manifest: object) -> dict[str, dict]:
    """Check reviewed evidence bindings without inferring any paper's license."""
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("schema_version")) is not int
        or manifest["schema_version"] != RIGHTS_SCHEMA
        or manifest.get("dataset_version") != VERSION
        or manifest.get("archives_sha256") != dataset.archives
        or not isinstance(manifest.get("papers"), list)
    ):
        raise QasperError("Rights manifest does not match the schema or QASPER release")
    accepted = {}
    seen = set()
    for entry in manifest["papers"]:
        if not isinstance(entry, dict):
            raise QasperError("Invalid rights record")
        paper_id = require_text(entry, "paper_id", "Rights record")
        split = require_text(entry, "split", paper_id)
        paper = dataset.papers.get(split, {}).get(paper_id)
        if paper is None or paper_id in seen:
            raise QasperError(f"{paper_id}: duplicate rights record or paper/split mismatch")
        seen.add(paper_id)
        status = require_text(entry, "status", paper_id)
        if status in ("unresolved", "excluded"):
            require_text(entry, "reason", paper_id)
            continue
        if status != "cleared" or not paper.has_body:
            raise QasperError(f"{paper_id}: invalid clearance status or missing paper body")
        if entry.get("title") != paper.title or entry.get("source_sha256") != source_digest(paper):
            raise QasperError(f"{paper_id}: reviewed title or paper content does not match")
        approved_uses = entry.get("approved_uses")
        if not isinstance(approved_uses, dict) or any(approved_uses.get(use) is not True for use in CLEARED_USES):
            raise QasperError(f"{paper_id}: explicit clearance for public excerpts, Gemini, and Supabase is required")
        license_id = require_text(entry, "license_id", paper_id)
        if license_id not in LICENSES or entry.get("license_url") != LICENSES[license_id]:
            raise QasperError(f"{paper_id}: license is outside the allowlist")
        source_version = require_text(entry, "source_version", paper_id)
        if (
            re.fullmatch(re.escape(paper_id) + r"v[1-9][0-9]*", source_version) is None
            or entry.get("source_url") != f"https://arxiv.org/abs/{source_version}"
        ):
            raise QasperError(f"{paper_id}: a versioned arXiv source URL is required")
        authors = entry.get("authors")
        if not isinstance(authors, list) or not authors or any(not isinstance(a, str) or not a.strip() for a in authors):
            raise QasperError(f"{paper_id}: missing or invalid authors")
        verified_on = require_text(entry, "verified_on", paper_id)
        try:
            if date.fromisoformat(verified_on).isoformat() != verified_on:
                raise ValueError
        except ValueError:
            raise QasperError(f"{paper_id}: expected ISO verification date YYYY-MM-DD") from None
        for key in ("license_evidence", "source_match_evidence", "third_party_review", "provider_rights_evidence"):
            require_text(entry, key, paper_id)
        accepted[paper_id] = {
            "paper_id": paper_id,
            "split": split,
            "status": status,
            "title": paper.title,
            "authors": authors,
            "source_version": source_version,
            "source_url": entry["source_url"],
            "source_sha256": entry["source_sha256"],
            "license_id": license_id,
            "license_url": entry["license_url"],
            "verified_on": verified_on,
            "approved_uses": {use: True for use in CLEARED_USES},
            "attribution": require_text(entry, "attribution", paper_id),
        }
    return accepted


@dataclass(frozen=True)
class ChunkConfig:
    target_words: int = 400
    overlap_words: int = 60

    def __post_init__(self):
        if not 0 <= self.overlap_words < self.target_words:
            raise QasperError("Require 0 <= overlap words < target words")


def paragraph_windows(paragraphs: tuple[str, ...], config: ChunkConfig):
    words = []
    boundaries = []
    for index, paragraph in enumerate(paragraphs):
        paragraph_words = [(index, word.start(), word.end()) for word in WORD.finditer(paragraph)]
        if paragraph_words:
            words.extend(paragraph_words)
            boundaries.append(len(words))

    start, previous_end = 0, 0
    while start < len(words):
        limit = min(start + config.target_words, len(words))
        # Favor a paragraph end when it contributes new text and leaves
        # enough space to advance after retaining the requested overlap.
        boundary_index = bisect_right(boundaries, limit) - 1
        end = limit
        if boundary_index >= 0:
            boundary = boundaries[boundary_index]
            if boundary > max(previous_end, start + config.overlap_words):
                end = boundary
        spans = []
        for index, char_start, char_end in words[start:end]:
            if spans and spans[-1]["paragraph_index"] == index:
                spans[-1]["char_end"] = char_end
            else:
                spans.append({"paragraph_index": index, "char_start": char_start, "char_end": char_end})
        yield end - start, spans
        if end == len(words):
            break
        previous_end = end
        start = end - config.overlap_words


def chunk_paper(paper: Paper, rights: dict, config: ChunkConfig, *, dataset_version: str = VERSION):
    sections = [("abstract", None, "Abstract", (paper.abstract,))]
    sections.extend(
        ("body", index, section.heading, section.paragraphs)
        for index, section in enumerate(paper.sections)
    )
    for part, section_index, heading, paragraphs in sections:
        for word_count, spans in paragraph_windows(paragraphs, config):
            text = "\n\n".join(
                paragraphs[span["paragraph_index"]][span["char_start"]:span["char_end"]]
                for span in spans
            )
            chunk = {
                "dataset_version": dataset_version,
                "paper_id": paper.paper_id,
                "split": paper.split,
                "paper_title": paper.title,
                "part": part,
                "section_index": section_index,
                "section_heading": heading,
                "paragraph_spans": spans,
                "text": text,
                "word_count": word_count,
            }
            chunk_id = digest(json_bytes({
                "chunk": chunk,
                "source_sha256": rights["source_sha256"],
                "config": asdict(config),
                "chunker": CHUNKER_VERSION,
            }))
            yield {
                "chunk_id": chunk_id, **chunk,
                **{key: rights[key] for key in (
                    "authors", "source_version", "source_url", "license_id", "license_url", "attribution",
                )},
            }


def build_artifacts(
    dataset: Dataset, rights_manifest: object, config: ChunkConfig, per_split: int,
    *, max_chunks: int | None = None, max_chunk_bytes: int | None = None,
) -> tuple[dict[str, bytes], dict]:
    summary = audit(dataset)
    if summary["cross_split_ids"]:
        raise QasperError("Cross-split paper overlap prevents corpus generation")
    rights = cleared_rights(dataset, rights_manifest)
    if per_split < 1:
        raise QasperError("Require at least one paper per split limit")
    selected = {
        split: select_ids((paper_id for paper_id in papers if paper_id in rights), per_split)
        for split, papers in dataset.papers.items()
    }
    if not any(selected.values()):
        raise QasperError("No eligible papers. A reviewed rights manifest is required for corpus generation.")

    chunks, records, selected_questions = [], [], {}
    chunk_bytes = 0
    for split, ids in selected.items():
        for paper_id in ids:
            paper = dataset.papers[split][paper_id]
            records.append(rights[paper_id])
            for chunk in chunk_paper(paper, rights[paper_id], config):
                if max_chunks is not None and len(chunks) >= max_chunks:
                    raise QasperError("Corpus exceeds the replay chunk limit")
                if max_chunk_bytes is not None:
                    chunk_bytes += len(json_bytes(chunk))
                    if chunk_bytes > max_chunk_bytes:
                        raise QasperError("Corpus exceeds the replay chunk byte limit")
                chunks.append(chunk)
        selected_questions[split] = sum(len(dataset.annotations[split][paper_id]) for paper_id in ids)
    return corpus_artifacts(chunks, records, {
        "dataset_version": VERSION,
        "archives_sha256": dataset.archives,
        "chunker": {"version": CHUNKER_VERSION, **asdict(config)},
        "selection_seed": SEED,
        "limit_per_split": per_split,
        "selected_paper_ids": selected,
        "selected_questions": selected_questions,
    })


def corpus_artifacts(chunks: list[dict], records: list[dict], metadata: dict) -> tuple[dict[str, bytes], dict]:
    artifacts = {}
    duplicate_ids = len(chunks) - len({chunk["chunk_id"] for chunk in chunks})
    lengths = sorted(chunk["word_count"] for chunk in chunks)
    if not lengths or not lengths[0] or duplicate_ids:
        raise QasperError("Corpus has empty chunks or duplicate chunk IDs")
    artifacts["retrieval/chunks.jsonl"] = b"".join(map(json_bytes, chunks))
    artifacts["rights.json"] = json_bytes({
        "schema_version": RIGHTS_SCHEMA, "dataset_version": metadata["dataset_version"],
        "archives_sha256": metadata["archives_sha256"], "papers": records,
    })
    manifest = {
        "schema_version": CORPUS_SCHEMA,
        **metadata,
        "chunk_count": len(chunks),
        "empty_chunks": 0,
        "duplicate_chunk_ids": duplicate_ids,
        "length_words": {
            "min": lengths[0], "median": median(lengths), "mean": mean(lengths),
            "max": lengths[-1], "p95": lengths[ceil(len(lengths) * 0.95) - 1],
        },
        "artifacts": {
            name: {"bytes": len(data), "sha256": digest(data)}
            for name, data in sorted(artifacts.items())
        },
    }
    artifacts["manifest.json"] = json_bytes(manifest)
    return artifacts, manifest


def evaluation_artifacts(dataset: Dataset, selected: dict[str, list[str]]) -> dict[str, bytes]:
    return {
        f"{split}.jsonl": b"".join(
            json_bytes({
                "paper_id": paper_id,
                "split": split,
                "qa": {
                    "question_id": qa["question_id"],
                    "question": qa["question"],
                    "answers": [{"answer": entry["answer"]} for entry in qa["answers"]],
                },
            })
            for paper_id in ids
            for qa in dataset.annotations[split][paper_id]
        )
        for split, ids in selected.items()
    }


def write_artifacts(output: Path, artifacts: dict[str, bytes]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_symlink():
        raise QasperError("Output must be a real directory")
    if not output.exists():
        with TemporaryDirectory(prefix=".qasper-", dir=output.parent) as temp:
            staged = Path(temp) / "corpus"
            staged.mkdir(mode=0o700)
            for name, content in artifacts.items():
                path = staged / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            try:
                staged.rename(output)
                return
            except OSError:
                if not output.is_dir():
                    raise
    # Identical reruns are safe. A changed corpus gets a new output directory.
    paths = set()
    for path in output.rglob("*"):
        mode = path.lstat().st_mode
        if stat.S_ISREG(mode):
            paths.add(path.relative_to(output).as_posix())
        elif not stat.S_ISDIR(mode):
            raise QasperError("Output contains a non-regular file or directory")
    if paths != artifacts.keys() or any((output / name).read_bytes() != artifacts[name] for name in paths):
        raise QasperError("Output differs from this run. Choose a new output directory.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("data/raw/qasper-v0.3"))
    commands = parser.add_subparsers(dest="command", required=True)
    audit_command = commands.add_parser("audit", help="Audit pinned archives and list rights-review candidates")
    audit_command.add_argument("--candidates", type=int, default=10)
    build_command = commands.add_parser("build", help="Build with a reviewed rights manifest")
    build_command.add_argument("--rights", type=Path, required=True)
    build_command.add_argument("--output", type=Path, required=True)
    build_command.add_argument("--evaluation-output", type=Path, help="Optional separate local directory for scoring data")
    build_command.add_argument("--per-split", type=int, default=10)
    build_command.add_argument("--target-words", type=int, default=400)
    build_command.add_argument("--overlap-words", type=int, default=60)
    args = parser.parse_args(argv)
    try:
        dataset = load_dataset(args.cache)
        if args.command == "audit":
            if args.candidates < 0:
                raise QasperError("Candidate count must be nonnegative")
            result = candidate_report(dataset, args.candidates)
        else:
            with args.rights.open("rb") as source:
                rights = load_json(source)
            config = ChunkConfig(args.target_words, args.overlap_words)
            artifacts, result = build_artifacts(dataset, rights, config, args.per_split)
            local_evaluation = None
            if args.evaluation_output is not None:
                corpus_path, evaluation_path = args.output.resolve(), args.evaluation_output.resolve()
                if corpus_path.is_relative_to(evaluation_path) or evaluation_path.is_relative_to(corpus_path):
                    raise QasperError("Corpus and local evaluation outputs must use disjoint directories")
                local_evaluation = evaluation_artifacts(dataset, result["selected_paper_ids"])
            write_artifacts(args.output, artifacts)
            if local_evaluation is not None:
                write_artifacts(args.evaluation_output, local_evaluation)
    except (OSError, EOFError, tarfile.TarError, QasperError) as error:
        print(f"QASPER: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    return int(args.command == "audit" and bool(result["cross_split_ids"]))


if __name__ == "__main__":
    raise SystemExit(main())
