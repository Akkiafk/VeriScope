"""Read and audit the pinned QASPER release without creating retrieval artifacts."""

from collections import Counter
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import tarfile


VERSION = "0.3.0"
SEED = "veriscope-qasper-v1"
SPLIT_FILES = {split: f"qasper-{split}-v0.3.json" for split in ("train", "dev", "test")}
PAPER_ID = re.compile(r"(?:[0-9]{4}\.[0-9]{4,5}|[a-z][a-z.-]*/[0-9]{7})")
ARCHIVES = {
    "qasper-train-dev-v0.3.tgz": (
        "a28fdf966db827bcee3d873107d6b6669864fb7ca8fbf73a192f5e39191bdb5a",
        {"train", "dev"},
        {"README.md"},
    ),
    "qasper-test-and-evaluator-v0.3.tgz": (
        "72a52a41193e2838b8074f80ac074b94f956b84886c36a61c58a7df4171bdd72",
        {"test"},
        {"README-test.md", "qasper_evaluator.py"},
    ),
}
MAX_MEMBER_BYTES = 40 * 1024 * 1024


class QasperError(ValueError):
    """A source integrity, input schema, or eligibility error."""


@dataclass(frozen=True)
class Section:
    heading: str | None
    paragraphs: tuple[str, ...]


@dataclass(frozen=True)
class Paper:
    paper_id: str
    split: str
    title: str
    abstract: str
    sections: tuple[Section, ...]

    @property
    def has_body(self) -> bool:
        return any(paragraph.strip() for section in self.sections for paragraph in section.paragraphs)


@dataclass
class Dataset:
    papers: dict[str, dict[str, Paper]]
    annotations: dict[str, dict[str, list]]
    archives: dict[str, str]


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise QasperError("Duplicate JSON object key (including possible duplicate paper IDs)")
        result[key] = value
    return result


def invalid_constant(_value: str) -> None:
    raise QasperError("Unexpected non-JSON numeric constant")


def load_json(stream) -> object:
    try:
        return json.load(stream, object_pairs_hook=unique_object, parse_constant=invalid_constant)
    except QasperError:
        raise
    except (ValueError, RecursionError):
        raise QasperError("Invalid JSON input") from None


def parse_split(split: str, source: object) -> tuple[dict[str, Paper], dict[str, list]]:
    if not isinstance(source, dict):
        raise QasperError(f"{split}: expected an object keyed by paper ID")
    papers, annotations = {}, {}
    for paper_id, record in source.items():
        if PAPER_ID.fullmatch(paper_id) is None or not isinstance(record, dict):
            raise QasperError(f"{split}: invalid paper identifier or record")
        label = f"{split}/{paper_id}"
        title, abstract = record.get("title"), record.get("abstract")
        if not isinstance(title, str) or not title.strip() or not isinstance(abstract, str):
            raise QasperError(f"{label}: invalid title or abstract")
        if not isinstance(record.get("full_text"), list) or not isinstance(record.get("qas"), list):
            raise QasperError(f"{label}: expected full_text and qas lists")
        sections = []
        for index, section in enumerate(record["full_text"]):
            if not isinstance(section, dict) or "section_name" not in section:
                raise QasperError(f"{label}: invalid section {index}")
            heading, paragraphs = section["section_name"], section.get("paragraphs")
            if heading is not None and not isinstance(heading, str):
                raise QasperError(f"{label}: invalid section heading {index}")
            if not isinstance(paragraphs, list) or any(not isinstance(p, str) for p in paragraphs):
                raise QasperError(f"{label}: invalid paragraphs in section {index}")
            sections.append(Section(heading, tuple(paragraphs)))
        question_ids = set()
        for question in record["qas"]:
            if (
                not isinstance(question, dict)
                or not isinstance(question.get("question_id"), str)
                or not question["question_id"].strip()
                or question["question_id"] in question_ids
                or not isinstance(question.get("question"), str)
                or not question["question"].strip()
                or not isinstance(question.get("answers"), list)
                or not question["answers"]
            ):
                raise QasperError(f"{label}: invalid question record")
            question_ids.add(question["question_id"])
            for entry in question["answers"]:
                answer = entry.get("answer") if isinstance(entry, dict) else None
                if (
                    not isinstance(answer, dict)
                    or type(answer.get("unanswerable")) is not bool
                    or "yes_no" not in answer
                    or (answer["yes_no"] is not None and type(answer["yes_no"]) is not bool)
                    or not isinstance(answer.get("free_form_answer"), str)
                ):
                    raise QasperError(f"{label}: invalid answer record")
                for key in ("evidence", "extractive_spans", "highlighted_evidence"):
                    items = answer.get(key)
                    if not isinstance(items, list) or any(not isinstance(item, str) for item in items):
                        raise QasperError(f"{label}: invalid {key} structure")
        papers[paper_id] = Paper(paper_id, split, title, abstract, tuple(sections))
        annotations[paper_id] = record["qas"]
    return papers, annotations


def read_archive(path: Path, checksum: str, expected: set[str], ancillary: set[str]) -> dict:
    # Use one open file for hashing and reading. Read allowlisted regular members
    # directly so the archive never controls output paths or permissions.
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != checksum:
            raise QasperError(f"{path.name}: SHA-256 mismatch")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as archive:
            members = {}
            for member in archive:
                if (
                    member.name not in expected | ancillary
                    or member.name in members
                    or member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
                    or member.sparse is not None
                    or not 0 <= member.size <= MAX_MEMBER_BYTES
                ):
                    raise QasperError(f"{path.name}: unexpected or unsafe archive member")
                members[member.name] = member
            if expected - members.keys():
                raise QasperError(f"{path.name}: missing required archive member")
            result = {}
            for name in sorted(expected):
                with archive.extractfile(members[name]) as payload:
                    result[name] = load_json(payload)
            return result


def load_dataset(cache: Path) -> Dataset:
    dataset = Dataset({}, {}, {})
    for archive, (checksum, splits, ancillary) in ARCHIVES.items():
        raw = read_archive(cache / archive, checksum, {SPLIT_FILES[s] for s in splits}, ancillary)
        for split in SPLIT_FILES:
            if split in splits:
                papers, annotations = parse_split(split, raw[SPLIT_FILES[split]])
                dataset.papers[split] = papers
                dataset.annotations[split] = annotations
        dataset.archives[archive] = checksum
    return dataset


def select_ids(paper_ids, count: int) -> list[str]:
    def rank(paper_id: str) -> tuple[bytes, str]:
        digest = sha256(f"{SEED}:{paper_id}".encode("utf-8")).digest()
        return digest, paper_id

    return sorted(paper_ids, key=rank)[:count]


def audit(dataset: Dataset) -> dict:
    split_counts = {}
    memberships = Counter()
    for split in SPLIT_FILES:
        papers = dataset.papers[split]
        memberships.update(papers.keys())
        counts = Counter(
            papers=len(papers), questions=0, answer_annotations=0,
            annotations_with_evidence=0, evidence_items=0,
            missing_body=0, blank_abstracts=0, blank_headings=0, blank_paragraphs=0,
            sections=0, body_words=0, abstract_words=0,
        )
        for paper in papers.values():
            counts["missing_body"] += not paper.has_body
            counts["blank_abstracts"] += not paper.abstract.strip()
            counts["abstract_words"] += len(paper.abstract.split())
            counts["sections"] += len(paper.sections)
            for section in paper.sections:
                counts["blank_headings"] += not (section.heading or "").strip()
                counts["blank_paragraphs"] += sum(not p.strip() for p in section.paragraphs)
                counts["body_words"] += sum(len(p.split()) for p in section.paragraphs)
            questions = dataset.annotations[split][paper.paper_id]
            counts["questions"] += len(questions)
            for question in questions:
                for entry in question["answers"]:
                    evidence = entry["answer"]["evidence"]
                    counts["answer_annotations"] += 1
                    counts["annotations_with_evidence"] += bool(evidence)
                    counts["evidence_items"] += len(evidence)
        split_counts[split] = dict(counts)
    return {
        "dataset_version": VERSION,
        "archives_sha256": dataset.archives,
        "splits": split_counts,
        "unique_paper_ids": len(memberships),
        "cross_split_ids": sorted(paper_id for paper_id, count in memberships.items() if count > 1),
    }
