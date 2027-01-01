"""Validated local scoring records and document-scoped evidence mapping."""

from collections import defaultdict
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
import unicodedata

from pipeline.corpus_persist import read_file
from pipeline.corpus_retrieve import RetrievalConfig, validate_request
from pipeline.qasper_ingest import digest, json_bytes
from pipeline.qasper_source import VERSION as QASPER_VERSION, load_json


SCHEMA_VERSION = 1
SPLITS = ("train", "dev", "test")
ANSWERABILITY = ("answerable", "unanswerable", "ambiguous")
MAX_DATASET_BYTES = 8 * 1024 * 1024
MAX_REFERENCES_BYTES = 12_000
BUILTIN = Path(__file__).with_name("evaluation_fixtures")


class EvaluationDataError(ValueError):
    """A scoring dataset is invalid or unauthorized."""


@dataclass(frozen=True)
class Gold:
    document_id: str
    chunk_id: str | None = None
    paragraph: str | None = None


@dataclass(frozen=True)
class Question:
    id: str
    split: str
    question: str
    answerability: str
    references: tuple[str, ...]
    gold: tuple[Gold, ...]
    paper_id: str | None
    corpus_id: str | None


@dataclass(frozen=True)
class Dataset:
    metadata: dict
    questions: tuple[Question, ...]
    sha256: str

    def select(self, split: str, limit: int | None) -> tuple[Question, ...]:
        selected = tuple(question for question in self.questions if question.split == split)
        if not selected:
            raise EvaluationDataError("The selected split is empty or missing.")
        return selected[:limit]


def identifier(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}", value) is not None


def text_value(value) -> bool:
    return isinstance(value, str) and bool(value.strip()) and all(
        unicodedata.category(char) not in ("Cc", "Cs") or char in "\t\r\n" for char in value
    )


def parse_question(record: dict) -> Question:
    if not isinstance(record, dict) or record.keys() != {
        "id", "split", "question", "answerability", "references", "gold", "paper_id", "corpus_id",
    }:
        raise EvaluationDataError("Invalid question record fields.")
    if not identifier(record["id"]) or record["split"] not in SPLITS or record["answerability"] not in ANSWERABILITY:
        raise EvaluationDataError("Invalid question ID, split or answerability.")
    if any(record[key] is not None and not identifier(record[key]) for key in ("paper_id", "corpus_id")):
        raise EvaluationDataError("Invalid question paper or corpus ID.")
    if not text_value(record["question"]):
        raise EvaluationDataError("Expected a nonempty question.")
    validate_request(record["question"], "evaluation", "bm25", RetrievalConfig(), False)
    references = record["references"]
    if not isinstance(references, list) or any(not text_value(ref) for ref in references):
        raise EvaluationDataError("Invalid answer references.")
    if len(json_bytes(references)) > MAX_REFERENCES_BYTES:
        raise EvaluationDataError("The reference answers exceed the scoring input limit.")
    if not isinstance(record["gold"], list):
        raise EvaluationDataError("Expected an array of evidence references.")
    if record["answerability"] == "unanswerable" and (references or record["gold"]):
        raise EvaluationDataError("Unanswerable questions must have empty references and gold evidence.")
    gold = []
    for ref in record["gold"]:
        if not isinstance(ref, dict) or not identifier(ref.get("document_id")):
            raise EvaluationDataError("Each gold reference requires a document ID.")
        if ref.keys() == {"document_id", "chunk_id"} and identifier(ref["chunk_id"]):
            gold.append(Gold(ref["document_id"], chunk_id=ref["chunk_id"]))
        elif ref.keys() == {"document_id", "paragraph"} and text_value(ref["paragraph"]):
            gold.append(Gold(ref["document_id"], paragraph=ref["paragraph"]))
        else:
            raise EvaluationDataError("A gold reference requires one chunk ID or paragraph.")
    return Question(
        record["id"], record["split"], record["question"].strip(), record["answerability"],
        tuple(dict.fromkeys(references)), tuple(dict.fromkeys(gold)), record["paper_id"], record["corpus_id"],
    )


def parse_dataset(payload: object) -> Dataset:
    if not isinstance(payload, dict) or payload.keys() != {
        "schema_version", "id", "version", "kind", "source", "authorization", "questions",
    } or type(payload["schema_version"]) is not int or payload["schema_version"] != SCHEMA_VERSION:
        raise EvaluationDataError("Unsupported evaluation dataset schema.")
    if not all(identifier(payload[key]) for key in ("id", "version", "source")):
        raise EvaluationDataError("Expected stable dataset, version and provenance IDs.")
    kind = payload["kind"]
    if (kind, payload["authorization"]) not in (
        ("synthetic", "original_synthetic"), ("research", "owner_reviewed"), ("research", "unreviewed"),
    ):
        raise EvaluationDataError("Invalid dataset classification or authorization.")
    if not isinstance(payload["questions"], list) or not payload["questions"]:
        raise EvaluationDataError("Expected a nonempty question array.")
    questions = sorted((parse_question(row) for row in payload["questions"]), key=lambda question: question.id)
    if len(questions) != len({question.id for question in questions}):
        raise EvaluationDataError("Duplicate question IDs across the dataset.")
    assigned = {}
    for question in questions:
        documents = {ref.document_id for ref in question.gold}
        if question.paper_id is not None:
            documents.add(question.paper_id)
        for document_id in documents:
            if assigned.setdefault(document_id, question.split) != question.split:
                raise EvaluationDataError("A scoring document crosses dataset splits.")
    metadata = {key: value for key, value in payload.items() if key != "questions"}
    return Dataset(metadata, tuple(questions), digest(json_bytes({**metadata, "questions": sorted(
        payload["questions"], key=lambda record: record["id"],
    )})))


def qasper_record(record: object) -> dict:
    """Convert one record from the existing QASPER scoring JSONL export."""
    if not isinstance(record, dict) or not identifier(record.get("paper_id")) or not isinstance(record.get("qa"), dict):
        raise EvaluationDataError("Invalid QASPER scoring record.")
    qa, paper = record["qa"], record["paper_id"]
    answers = qa.get("answers")
    if not isinstance(answers, list) or not answers:
        raise EvaluationDataError("Expected QASPER answer annotations.")
    labels, references, gold = set(), [], []
    for item in answers:
        annotation = item.get("answer") if isinstance(item, dict) else None
        if not isinstance(annotation, dict) or type(annotation.get("unanswerable")) is not bool:
            raise EvaluationDataError("Invalid QASPER answer annotation.")
        unanswerable = annotation["unanswerable"]
        labels.add(unanswerable)
        yes_no, free_form = annotation.get("yes_no"), annotation.get("free_form_answer")
        spans, evidence = annotation.get("extractive_spans"), annotation.get("evidence")
        if (
            "yes_no" not in annotation or (yes_no is not None and type(yes_no) is not bool)
            or not isinstance(free_form, str) or not isinstance(spans, list) or not isinstance(evidence, list)
            or any(not isinstance(value, str) for value in [*spans, *evidence])
        ):
            raise EvaluationDataError("Invalid QASPER answer or evidence fields.")
        if not unanswerable:
            reference = ("yes" if yes_no else "no") if yes_no is not None else free_form.strip() or " ".join(spans)
            if reference.strip():
                references.append(reference)
            if any(not text_value(value) for value in evidence):
                raise EvaluationDataError("Invalid QASPER evidence paragraph.")
            gold.extend({"document_id": paper, "paragraph": value} for value in evidence)
    label = "ambiguous" if len(labels) > 1 else "unanswerable" if True in labels else "answerable"
    return {
        "id": qa.get("question_id"), "question": qa.get("question"), "paper_id": paper, "corpus_id": None,
        "split": record.get("split"), "answerability": label, "references": references, "gold": gold,
    }


def load_dataset(path: Path | None, *, qasper_jsonl: bool = False, reviewed: bool = False) -> Dataset:
    if path is None:
        metadata = load_json(BytesIO(read_file(BUILTIN / "manifest.json", MAX_DATASET_BYTES)))
        questions = []
        for split in ("dev", "test"):
            records = load_json(BytesIO(read_file(BUILTIN / f"{split}.json", MAX_DATASET_BYTES)))
            if not isinstance(records, list) or any(
                not isinstance(record, dict) or record.get("split") != split for record in records
            ):
                raise EvaluationDataError("Built-in scoring file does not match its assigned split.")
            questions.extend(records)
        return parse_dataset({**metadata, "questions": questions})
    source = read_file(path, MAX_DATASET_BYTES)
    if not qasper_jsonl:
        return parse_dataset(load_json(BytesIO(source)))
    return parse_dataset({
        "schema_version": SCHEMA_VERSION, "id": "qasper", "version": QASPER_VERSION, "kind": "research",
        "source": "allenai/qasper-v0.3.0", "authorization": "owner_reviewed" if reviewed else "unreviewed",
        "questions": [qasper_record(load_json(BytesIO(line))) for line in source.splitlines() if line.strip()],
    })


def normalize_paragraph(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


@dataclass(frozen=True)
class DocumentEvidence:
    chunks: frozenset[str]
    paragraphs: dict[str, list[set[str]]]


def index_document(rows: list[dict]) -> DocumentEvidence:
    """Reassemble source paragraphs from ordered, exact text slices in stored chunks."""
    locations = defaultdict(list)
    for row in rows:
        offset = 0
        for span in row["paragraph_spans"]:
            start, end = span["char_start"], span["char_end"]
            fragment = row["text"][offset:offset + end - start]
            locations[row["part"], row["section_index"], span["paragraph_index"]].append(
                (start, end, fragment, row["chunk_id"]),
            )
            offset += end - start + 2  # The chunker joins slices with two newlines.
        if offset != len(row["text"]) + 2:
            raise EvaluationDataError("Stored chunk text disagrees with its source spans.")
    paragraphs = defaultdict(list)
    for slices in locations.values():
        text, offset = "", 0
        ids = set()
        for start, end, fragment, chunk in sorted(slices):
            overlap = min(offset, end) - start
            if overlap > 0 and text[start:start + overlap] != fragment[:overlap]:
                raise EvaluationDataError("Overlapping source spans disagree.")
            if end > offset:
                text += " " * max(0, start - offset) + fragment[max(0, overlap):]
                offset = end
            ids.add(chunk)
        paragraphs[normalize_paragraph(text)].append(ids)
    return DocumentEvidence(frozenset(row["chunk_id"] for row in rows), dict(paragraphs))


def map_gold(gold: tuple[Gold, ...], index: dict[str, DocumentEvidence]) -> tuple[set[str], list[dict]]:
    relevant, mappings = set(), []
    for ref in gold:
        document = index.get(ref.document_id)
        matches = []
        if document is not None:
            if ref.chunk_id is not None:
                matches = [{ref.chunk_id}] if ref.chunk_id in document.chunks else []
            else:
                matches = document.paragraphs.get(normalize_paragraph(ref.paragraph), [])
        status = "mapped" if len(matches) == 1 else "ambiguous" if matches else "unmapped"
        ids = sorted(matches[0]) if status == "mapped" else []
        relevant.update(ids)
        mappings.append({"document_id": ref.document_id, "status": status, "chunk_ids": ids})
    return relevant, mappings
