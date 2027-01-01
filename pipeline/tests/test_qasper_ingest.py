from copy import deepcopy
import gzip
from hashlib import sha256
from io import BytesIO
import json
import tarfile

import pytest

from pipeline import qasper_ingest as ingest
from pipeline import qasper_source as source


def record(label):
    return {
        "title": f"Synthetic paper {label}",
        "abstract": "An example abstract.",
        "full_text": [
            {"section_name": "Methods", "paragraphs": ["one two three", "  ", "four five six seven"]},
            {"section_name": None, "paragraphs": ["a b c d e f g h i j k l m n o p q"]},
        ],
        "qas": [{
            "question": f"QUESTION_SENTINEL_{label}",
            "question_id": f"q-{label}",
            "question_writer": "Synthetic worker metadata",
            "answers": [{"answer": {
                "free_form_answer": f"ANSWER_SENTINEL_{label}", "evidence": [f"EVIDENCE_SENTINEL_{label}"],
                "unanswerable": False, "yes_no": None, "extractive_spans": [], "highlighted_evidence": [],
            }}],
        }],
    }


def make_archive(path, members):
    with (
        path.open("wb") as stream,
        gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w") as archive,
    ):
        for name, content in members:
            info = tarfile.TarInfo(name)
            if isinstance(content, bytes):
                info.size = len(content)
                archive.addfile(info, BytesIO(content))
            else:
                info.type, info.linkname = content
                archive.addfile(info)
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def pinned_fixture(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    ids = {"train": "2001.00001", "dev": "2001.00002", "test": "2001.00003"}
    archives = {}
    for split, paper_id in ids.items():
        filename = f"{split}.tgz"
        checksum = make_archive(cache / filename, [
            (source.SPLIT_FILES[split], ingest.json_bytes({paper_id: record(split)})),
        ])
        archives[filename] = (checksum, {split}, set())
    monkeypatch.setattr(source, "ARCHIVES", archives)
    return cache, source.load_dataset(cache)


def reviewed_entry(paper):
    source_version = f"{paper.paper_id}v1"
    return {
        "paper_id": paper.paper_id,
        "split": paper.split,
        "title": paper.title,
        "source_sha256": ingest.source_digest(paper),
        "status": "cleared",
        "authors": ["Synthetic Author"],
        "source_version": source_version,
        "source_url": f"https://arxiv.org/abs/{source_version}",
        "license_id": "CC0-1.0",
        "license_url": ingest.LICENSES["CC0-1.0"],
        "verified_on": "2027-01-01",
        "license_evidence": "Synthetic test fixture, no license assertion about a real paper",
        "source_match_evidence": "Synthetic test evidence",
        "third_party_review": "Synthetic test evidence",
        "provider_rights_evidence": "Synthetic test evidence",
        "approved_uses": {use: True for use in ingest.CLEARED_USES},
        "attribution": "Synthetic Author, normalized excerpts from a test fixture.",
    }


@pytest.fixture
def rights(pinned_fixture):
    _, dataset = pinned_fixture
    return {
        "dataset_version": source.VERSION,
        "schema_version": ingest.RIGHTS_SCHEMA,
        "archives_sha256": dataset.archives,
        "papers": [reviewed_entry(paper) for split in dataset.papers.values() for paper in split.values()],
    }


def test_archive_audit_and_stable_selection(pinned_fixture):
    _, dataset = pinned_fixture
    candidates = ingest.candidate_report(dataset, 10)
    assert candidates["unique_paper_ids"] == 3
    assert candidates["cross_split_ids"] == []
    assert candidates["splits"]["test"]["questions"] == 1
    assert candidates["splits"]["test"]["annotations_with_evidence"] == 1
    assert candidates["splits"]["test"]["blank_headings"] == 1
    assert candidates["splits"]["test"]["blank_paragraphs"] == 1
    assert "SENTINEL" not in json.dumps(candidates)
    ids = ["2001.00001", "2001.00002", "2001.00003"]
    assert source.select_ids(ids, 2) == source.select_ids(reversed(ids), 2)
    assert source.select_ids(ids, 2) == sorted(
        ids, key=lambda i: sha256(f"veriscope-qasper-v1:{i}".encode()).digest()
    )[:2]


@pytest.mark.parametrize("bad_member", [
    ("../expected.json", b"{}"),
    ("/expected.json", b"{}"),
    ("extra.json", b"{}"),
    ("expected.json", b"{}"),
    ("README.md", (tarfile.SYMTYPE, "../secret")),
    ("README.md", (tarfile.LNKTYPE, "../secret")),
])
def test_archive_rejects_unexpected_paths_types_and_duplicate_names(tmp_path, bad_member):
    path = tmp_path / "file.tgz"
    checksum = make_archive(path, [("expected.json", b"{}"), bad_member])
    with pytest.raises(source.QasperError, match="unexpected or unsafe"):
        source.read_archive(path, checksum, {"expected.json"}, {"README.md"})


def test_archive_checks_integrity_before_parsing_and_requires_member(tmp_path):
    path = tmp_path / "file.tgz"
    checksum = make_archive(path, [("README.md", b"Only the README")])
    with pytest.raises(source.QasperError, match="SHA-256 mismatch"):
        source.read_archive(path, "0" * 64, {"expected.json"}, {"README.md"})
    with pytest.raises(source.QasperError, match="missing required"):
        source.read_archive(path, checksum, {"expected.json"}, {"README.md"})


@pytest.mark.parametrize("bad_json", [
    b'{"2001.00001":{},"2001.00001":{}}',
    b'{"x":NaN}',
    b'{"x":',
])
def test_json_rejects_duplicates_and_invalid_input(bad_json):
    with pytest.raises(source.QasperError):
        source.load_json(BytesIO(bad_json))


@pytest.mark.parametrize(("key", "value"), [
    ("title", ""),
    ("abstract", None),
    ("full_text", [{}]),
    ("full_text", [{"section_name": "Methods", "paragraphs": [False]}]),
    ("qas", [{"question_id": "abc", "answers": []}]),
])
def test_parse_rejects_invalid_shapes(key, value):
    item = record("dev")
    item[key] = value
    with pytest.raises(source.QasperError, match="dev/2001.00001"):
        source.parse_split("dev", {"2001.00001": item})


def test_parse_preserves_source_positions_and_reports_missing_body():
    item = record("dev")
    item["full_text"] = [{"section_name": None, "paragraphs": ["", "  ", "\n"]}]
    records, labels = source.parse_split("dev", {"2001.00001": item})
    paper = records["2001.00001"]
    assert not paper.has_body
    assert paper.sections[0].paragraphs == ("", "  ", "\n")
    assert labels[paper.paper_id] == item["qas"]


@pytest.mark.parametrize(("field", "value"), [
    ("unanswerable", 0), ("yes_no", "false"), ("free_form_answer", []),
    ("evidence", None), ("extractive_spans", [1]), ("highlighted_evidence", {}),
])
def test_parse_rejects_invalid_scoring_fields(field, value):
    item = record("dev")
    item["qas"][0]["answers"][0]["answer"][field] = value
    with pytest.raises(source.QasperError, match="dev/2001.00001"):
        source.parse_split("dev", {"2001.00001": item})


def test_parse_rejects_duplicate_question_ids_in_a_paper():
    item = record("dev")
    item["qas"].append(deepcopy(item["qas"][0]))
    with pytest.raises(source.QasperError, match="invalid question record"):
        source.parse_split("dev", {"2001.00001": item})


@pytest.mark.parametrize(("key", "value"), [
    ("split", "test"),
    ("paper_id", "2001.99999"),
    ("title", "Different title"),
    ("source_sha256", "0" * 64),
    ("status", "unknown"),
    ("license_id", "CC-BY-NC-4.0"),
    ("license_url", "https://arxiv.org/licenses/nonexclusive-distrib/1.0/"),
    ("source_version", "2001.00001"),
    ("source_url", "https://arxiv.org/abs/2001.00001"),
    ("authors", []),
    ("verified_on", "20270101"),
    ("source_match_evidence", ""),
    ("third_party_review", ""),
    ("provider_rights_evidence", ""),
])
def test_build_fails_closed_for_invalid_clearance(pinned_fixture, rights, key, value):
    _, dataset = pinned_fixture
    rights["papers"][0][key] = value
    with pytest.raises(source.QasperError):
        ingest.build_artifacts(dataset, rights, ingest.ChunkConfig(), 10)


@pytest.mark.parametrize("value", [None, False, 1, "true"])
def test_build_requires_explicit_provider_and_public_clearance(pinned_fixture, rights, value):
    _, dataset = pinned_fixture
    rights["papers"][0]["approved_uses"]["gemini_processing"] = value
    with pytest.raises(source.QasperError, match="explicit clearance"):
        ingest.build_artifacts(dataset, rights, ingest.ChunkConfig(), 10)


def test_build_rejects_wrong_release_duplicate_rights_and_overlap(pinned_fixture, rights):
    _, dataset = pinned_fixture
    with pytest.raises(source.QasperError, match="release"):
        ingest.build_artifacts(dataset, {**rights, "archives_sha256": {}}, ingest.ChunkConfig(), 10)
    with pytest.raises(source.QasperError, match="duplicate rights"):
        ingest.cleared_rights(dataset, {**rights, "papers": rights["papers"] * 2})
    paper = next(iter(dataset.papers["train"].values()))
    dataset.papers["dev"][paper.paper_id] = paper
    dataset.annotations["dev"][paper.paper_id] = []
    with pytest.raises(source.QasperError, match="overlap"):
        ingest.build_artifacts(dataset, rights, ingest.ChunkConfig(), 10)


def test_unresolved_and_unlisted_papers_cannot_enter_artifacts(pinned_fixture, rights):
    _, dataset = pinned_fixture
    rights["papers"] = [
        {**rights["papers"][0], "status": "unresolved", "reason": "Version match pending"},
        rights["papers"][2],
    ]
    artifacts, manifest = ingest.build_artifacts(dataset, rights, ingest.ChunkConfig(), 10)
    assert manifest["selected_paper_ids"] == {"train": [], "dev": [], "test": ["2001.00003"]}
    assert all(b"2001.00001" not in content and b"2001.00002" not in content for content in artifacts.values())
    evaluations = ingest.evaluation_artifacts(dataset, manifest["selected_paper_ids"])
    assert evaluations["train.jsonl"] == evaluations["dev.jsonl"] == b""
    with pytest.raises(source.QasperError, match="No eligible papers"):
        ingest.build_artifacts(dataset, {**rights, "papers": []}, ingest.ChunkConfig(), 10)


def test_chunk_bounds_overlap_provenance_and_no_cross_section(pinned_fixture, rights):
    _, dataset = pinned_fixture
    paper = next(iter(dataset.papers["train"].values()))
    config = ingest.ChunkConfig(6, 2)
    chunks = list(ingest.chunk_paper(paper, rights["papers"][0], config))
    assert chunks == list(ingest.chunk_paper(paper, rights["papers"][0], config))
    assert [chunk["section_index"] for chunk in chunks] == [None, 0, 0, 1, 1, 1, 1]
    assert chunks[1]["text"] == "one two three"
    assert chunks[2]["paragraph_spans"][-1]["paragraph_index"] == 2
    oversized = [chunk["text"].split() for chunk in chunks if chunk["section_index"] == 1]
    for first, second in zip(oversized, oversized[1:]):
        assert first[-2:] == second[:2]
    assert oversized[0] + [word for part in oversized[1:] for word in part[2:]] == list("abcdefghijklmnopq")
    for chunk in chunks:
        assert 0 < chunk["word_count"] == len(chunk["text"].split()) <= 6
        index = chunk["section_index"]
        paragraphs = (paper.abstract,) if index is None else paper.sections[index].paragraphs
        assert chunk["text"] == "\n\n".join(
            paragraphs[s["paragraph_index"]][s["char_start"]:s["char_end"]]
            for s in chunk["paragraph_spans"]
        )
        assert chunk["attribution"] == rights["papers"][0]["attribution"]
    changed = list(ingest.chunk_paper(paper, rights["papers"][0], ingest.ChunkConfig(7, 2)))
    assert chunks[0]["text"] == changed[0]["text"]
    assert chunks[0]["chunk_id"] != changed[0]["chunk_id"]


@pytest.mark.parametrize("target, overlap", [(0, 0), (6, 6), (6, -1)])
def test_invalid_chunk_parameters(target, overlap):
    with pytest.raises(source.QasperError):
        ingest.ChunkConfig(target, overlap)


def test_cli_reproducible_artifacts_and_no_label_leakage(pinned_fixture, rights, tmp_path, capsys):
    cache, dataset = pinned_fixture
    path = tmp_path / "rights.json"
    path.write_bytes(ingest.json_bytes(rights))
    output = tmp_path / "result"
    evaluation = tmp_path / "scoring"
    args = ["--cache", str(cache), "build", "--rights", str(path), "--output", str(output)]
    assert ingest.main(args) == 0
    first = capsys.readouterr().out
    assert ingest.main(args) == 0
    assert capsys.readouterr().out == first
    manifest = json.loads(first)
    assert json.loads((output / "manifest.json").read_bytes()) == manifest
    assert manifest["chunk_count"] == 9
    assert manifest["selected_questions"] == {"train": 1, "dev": 1, "test": 1}
    assert manifest["empty_chunks"] == manifest["duplicate_chunk_ids"] == 0
    for name, info in manifest["artifacts"].items():
        content = (output / name).read_bytes()
        assert info == {"bytes": len(content), "sha256": sha256(content).hexdigest()}
        assert b"SENTINEL" not in content
    assert not (output / "evaluation").exists()
    assert not evaluation.exists()
    assert ingest.main([*args, "--evaluation-output", str(output / "scoring")]) == 1
    assert "disjoint directories" in capsys.readouterr().err
    assert ingest.main([*args, "--evaluation-output", str(evaluation)]) == 0
    assert capsys.readouterr().out == first
    local_test = (evaluation / "test.jsonl").read_bytes()
    assert b"EVIDENCE_SENTINEL_test" in local_test
    assert b"Synthetic worker metadata" not in local_test
    assert all(b"Synthetic test evidence" not in (output / name).read_bytes() for name in manifest["artifacts"])

    second_output = tmp_path / "second-result"
    second_evaluation = tmp_path / "second-scoring"
    assert ingest.main([
        "--cache", str(cache), "build", "--rights", str(path),
        "--output", str(second_output), "--evaluation-output", str(second_evaluation),
    ]) == 0
    assert capsys.readouterr().out == first
    for name in [*manifest["artifacts"], "manifest.json"]:
        assert (output / name).read_bytes() == (second_output / name).read_bytes()
    for name in ("train.jsonl", "dev.jsonl", "test.jsonl"):
        assert (evaluation / name).read_bytes() == (second_evaluation / name).read_bytes()

    reordered = {**rights, "papers": list(reversed(rights["papers"]))}
    artifacts, _ = ingest.build_artifacts(dataset, reordered, ingest.ChunkConfig(), 10)
    assert artifacts == {
        p.relative_to(output).as_posix(): p.read_bytes() for p in output.rglob("*") if p.is_file()
    }
    changed = deepcopy(artifacts)
    changed["retrieval/chunks.jsonl"] += b"\n"
    with pytest.raises(source.QasperError, match="Output differs"):
        ingest.write_artifacts(output, changed)
    assert (output / "retrieval/chunks.jsonl").read_bytes() == artifacts["retrieval/chunks.jsonl"]


def test_existing_output_rejects_symlinks(tmp_path):
    target = tmp_path / "identical.json"
    target.write_bytes(b"{}")
    output = tmp_path / "output"
    output.mkdir()
    (output / "manifest.json").symlink_to(target)
    with pytest.raises(source.QasperError, match="non-regular"):
        ingest.write_artifacts(output, {"manifest.json": b"{}"})


def test_build_with_empty_rights_writes_no_files(pinned_fixture, rights, tmp_path, capsys):
    cache, _ = pinned_fixture
    path = tmp_path / "rights.json"
    path.write_bytes(ingest.json_bytes({**rights, "papers": []}))
    output = tmp_path / "result"
    assert ingest.main(["--cache", str(cache), "build", "--rights", str(path), "--output", str(output)]) == 1
    assert "No eligible papers" in capsys.readouterr().err
    assert not output.exists()
