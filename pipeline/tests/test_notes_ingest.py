import asyncio
from collections import defaultdict
import json
import os
from pathlib import Path
import shutil

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import pytest

from pipeline.corpus_embed import DOCUMENT_CONFIG, DOCUMENT_TEMPLATE, MODEL, check_input_size
from pipeline.corpus_persist import DOCUMENT_COLUMNS, ArtifactError, load_corpus, persist_rows, validated_bundle
from pipeline.corpus_retrieve import PASSAGE_COLUMNS, RetrievalConfig, retrieve_snapshot
from pipeline.grounded_answer import build_context
from pipeline.notes_ingest import CONFIG, CORPUS_ID, build_preview, main, parse_note
from pipeline.qasper_ingest import WORD, digest, source_digest, write_artifacts
from pipeline.qasper_source import QasperError


SOURCE = Path(__file__).resolve().parents[2] / "corpora" / "veriscope-technical-notes" / "source-manifest.json"
AUTHORIZATION = SOURCE.with_name("owner-authorization.json")


@pytest.fixture
def source_copy(tmp_path):
    return shutil.copytree(SOURCE.parent, tmp_path / "notes") / SOURCE.name


def test_preview_reproduces_source_and_resolves_all_passages(tmp_path):
    bundle, report = build_preview(SOURCE)
    assert (bundle, report) == build_preview(SOURCE)
    output = tmp_path / "draft"
    assert main(["--source-manifest", str(SOURCE), "--output", str(output)]) == 0
    assert main(["--source-manifest", str(SOURCE), "--output", str(output)]) == 0
    assert validated_bundle(output) == (bundle, report)

    manifest = json.loads(SOURCE.read_bytes())
    assert len(manifest["documents"]) == len(report["documents"]) == 6
    notes = {
        item["document_id"]: parse_note(
            SOURCE.with_name(f'{item["document_id"]}.md').read_bytes(), item["document_id"], item["title"],
        )
        for item in manifest["documents"]
    }
    assert 1 <= report["chunk_count"] <= 50
    assert all(600 <= document["words"] <= 1000 for document in report["documents"].values())
    chunks = [json.loads(line) for line in bundle["retrieval/chunks.jsonl"].splitlines()]
    assert len(chunks) == len({c["chunk_id"] for c in chunks}) == len({c["text"] for c in chunks})
    assert report["corpus_id"] == report["dataset_version"] == CORPUS_ID
    assert report["validation_status"] == "offline-preview-unresolved"
    assert set(bundle) == {"manifest.json", "rights.json", "retrieval/chunks.jsonl"}

    by_section = defaultdict(list)
    for chunk in chunks:
        note = notes[chunk["paper_id"]]
        section = note.sections[chunk["section_index"]]
        assert chunk["split"] == "technical-notes"
        assert chunk["section_heading"] == section.heading
        assert chunk["dataset_version"] == CORPUS_ID
        assert chunk["part"] == "body"
        positions = []
        excerpt = []
        for span in chunk["paragraph_spans"]:
            index = span["paragraph_index"]
            start, end = span["char_start"], span["char_end"]
            paragraph = section.paragraphs[index]
            excerpt.append(paragraph[start:end])
            positions.extend((index, word.start()) for word in WORD.finditer(paragraph) if start <= word.start() < end)
        assert "\n\n".join(excerpt) == chunk["text"]
        assert len(positions) == chunk["word_count"] <= CONFIG.target_words
        check_input_size(DOCUMENT_TEMPLATE.format(title=note.title, content=chunk["text"]))
        by_section[(note.paper_id, chunk["section_index"])].append(positions)

    assert len(by_section) == sum(len(note.sections) for note in notes.values())
    assert any(len(windows) > 1 for windows in by_section.values())
    for (document_id, section_index), windows in by_section.items():
        section = notes[document_id].sections[section_index]
        source_positions = [
            (i, word.start()) for i, paragraph in enumerate(section.paragraphs) for word in WORD.finditer(paragraph)
        ]
        assert windows[0][0] == source_positions[0] and windows[-1][-1] == source_positions[-1]
        covered = windows[0].copy()
        for previous, current in zip(windows, windows[1:]):
            assert previous[-CONFIG.overlap_words:] == current[:CONFIG.overlap_words]
            covered.extend(current[CONFIG.overlap_words:])
        assert covered == source_positions


def test_preview_rights_cannot_load_under_either_purpose(tmp_path):
    bundle, _ = build_preview(SOURCE)
    rights = json.loads(bundle["rights.json"])["papers"]
    assert len(rights) == 6
    for note in rights:
        assert note["status"] == "unresolved"
        assert note["verified_on"] is None and note["license_url"] is None
        assert note["approved_uses"] == {
            "gemini_processing": False, "public_excerpts": False, "supabase_storage": False,
        }

    output = tmp_path / "draft"
    write_artifacts(output, bundle)
    with pytest.raises(ArtifactError, match="approved source replay"):
        load_corpus(output, "fixture-draft", "integration_fixture")
    with pytest.raises(ArtifactError, match="approved notes v1 bundle"):
        load_corpus(output, CORPUS_ID, "production_eligible", cache=SOURCE.parent, rights=AUTHORIZATION)


@pytest.fixture
def approved_output(tmp_path):
    output = tmp_path / "approved"
    bundle, _ = build_preview(SOURCE, authorization=AUTHORIZATION.read_bytes())
    write_artifacts(output, bundle)
    return output


def test_approved_notes_replay_to_storage_rows(approved_output):
    corpus = load_corpus(
        approved_output, CORPUS_ID, "production_eligible", cache=SOURCE.parent, rights=AUTHORIZATION,
    )
    assert corpus.counts == {"corpora": 1, "documents": 6, "chunks": 32}
    provenance = corpus.corpus[-1]
    assert provenance["owner_clearance_sha256"] == digest(AUTHORIZATION.read_bytes())
    assert provenance["source_manifest_sha256"] == digest(SOURCE.read_bytes())
    for row in corpus.documents:
        document = dict(zip(DOCUMENT_COLUMNS, row, strict=True))
        assert document["source_url"].startswith("https://") and document["evaluation_split"] is None
        assert document["license_id"] == "veriscope-owner-authorization-v1"
        assert document["license_url"].endswith("/owner-authorization.json")
        assert document["rights_status"] == "cleared"
        assert document["public_excerpts_approved"]
        assert document["gemini_processing_approved"]
        assert document["supabase_storage_approved"]
    assert {chunk[1] for chunk in corpus.chunks} == {
        json.loads(line)["chunk_id"] for line in build_preview(SOURCE)[0]["retrieval/chunks.jsonl"].splitlines()
    }


@pytest.mark.parametrize("change", ["receipt", "manifest", "document", "bundle", "corpus-id"])
def test_approved_notes_reject_changed_inputs(approved_output, source_copy, change):
    receipt = source_copy.with_name(AUTHORIZATION.name)
    corpus_id = CORPUS_ID
    if change == "receipt":
        receipt.write_bytes(receipt.read_bytes() + b"\n")
    elif change == "manifest":
        source_copy.write_bytes(source_copy.read_bytes() + b"\n")
    elif change == "document":
        document = source_copy.with_name("dense-retrieval.md")
        document.write_bytes(document.read_bytes() + b"\n")
    elif change == "bundle":
        manifest = approved_output / "manifest.json"
        metadata = json.loads(manifest.read_bytes())
        rights = approved_output / "rights.json"
        forged = rights.read_bytes().replace(b"VeriScope technical notes", b"Forged attribution")
        rights.write_bytes(forged)
        metadata["artifacts"]["rights.json"] = {"bytes": len(forged), "sha256": digest(forged)}
        manifest.write_text(json.dumps(metadata))
    else:
        corpus_id = "other-corpus"
    with pytest.raises(ArtifactError):
        load_corpus(approved_output, corpus_id, "production_eligible", cache=source_copy.parent, rights=receipt)


@pytest.mark.parametrize("value", [True, 0, None])
def test_manifest_cannot_promote_draft(source_copy, value):
    manifest = json.loads(source_copy.read_bytes())
    manifest["approved_uses"]["gemini_processing"] = value
    source_copy.write_text(json.dumps(manifest))
    with pytest.raises(QasperError, match="all approvals explicitly false"):
        build_preview(source_copy)


@pytest.mark.parametrize("rehash_file", [False, True])
def test_source_edit_fails_both_hash_bindings(source_copy, rehash_file):
    manifest = json.loads(source_copy.read_bytes())
    entry = manifest["documents"][0]
    source = source_copy.with_name(f'{entry["document_id"]}.md')
    changed = source.read_bytes() + b"\nA changed paragraph.\n"
    source.write_bytes(changed)
    if rehash_file:
        entry["file_sha256"] = digest(changed)
        source_copy.write_text(json.dumps(manifest))
    error = "normalized source SHA-256 mismatch" if rehash_file else "source file SHA-256 mismatch"
    with pytest.raises(QasperError, match=error):
        build_preview(source_copy)


def test_duplicate_document_id_is_rejected(source_copy):
    manifest = json.loads(source_copy.read_bytes())
    manifest["documents"].append(manifest["documents"][0])
    source_copy.write_text(json.dumps(manifest))
    with pytest.raises(QasperError, match="duplicate note document ID"):
        build_preview(source_copy)


def test_renamed_copy_is_rejected_even_with_matching_hashes(source_copy):
    manifest = json.loads(source_copy.read_bytes())
    first = manifest["documents"][0]
    data = source_copy.with_name(f'{first["document_id"]}.md').read_bytes()
    title, document_id = "Copied note", "copied-note"
    changed = data.replace(first["title"].encode(), title.encode(), 1)
    source_copy.with_name(f"{document_id}.md").write_bytes(changed)
    manifest["documents"].append({
        "document_id": document_id, "title": title, "file_sha256": digest(changed),
        "source_sha256": source_digest(parse_note(changed, document_id, title)),
    })
    source_copy.write_text(json.dumps(manifest))
    with pytest.raises(QasperError, match="Duplicate normalized note body"):
        build_preview(source_copy)


def test_preview_passages_fit_exact_dense_bm25_and_hybrid_queries(approved_output):
    socket = os.getenv("VERISCOPE_TEST_PG_SOCKET")
    if not socket:
        pytest.skip("Set VERISCOPE_TEST_PG_SOCKET for disposable local pgvector integration.")
    assert Path(socket).is_absolute() and Path(socket).is_dir()
    bundle, _ = build_preview(SOURCE)
    chunks = [json.loads(line) for line in bundle["retrieval/chunks.jsonl"].splitlines()]
    chunks_by_id = {row["chunk_id"]: row for row in chunks}
    table = sql.Identifier("notes_preview")
    statement = sql.SQL("""
        INSERT INTO {} ({}, embedding, embedding_model, embedding_config, embedded_content_sha256, content_sha256)
        VALUES ({}, %s::extensions.vector, %s, %s, %s, %s)
    """).format(table, PASSAGE_COLUMNS, sql.SQL(", ").join(sql.Placeholder() for _ in range(17)))
    vector = [1.0, 0.0] + [0.0] * 766
    orthogonal = [0.0, 1.0] + [0.0] * 766
    calls = []

    async def mock_embed(prompt):
        calls.append(prompt)
        return vector

    with psycopg.connect(host=socket, port=os.environ["VERISCOPE_TEST_PG_PORT"], dbname="postgres") as connection:
        with connection.transaction(force_rollback=True), connection.cursor(row_factory=dict_row) as cursor:
            # This temporary projection exercises the existing read path without
            # promoting the unresolved corpus or writing to any serving table.
            cursor.execute("CREATE TEMP TABLE notes_preview AS SELECT * FROM veriscope.production_chunks WITH NO DATA")
            ordinals = defaultdict(int)
            for chunk in chunks:
                document_id = chunk["paper_id"]
                text_hash = digest(chunk["text"].encode())
                row = (
                    CORPUS_ID, chunk["chunk_id"], document_id, ordinals[document_id], chunk["text"], chunk["part"],
                    chunk["section_index"], chunk["section_heading"], Jsonb(chunk["paragraph_spans"]), document_id,
                    chunk["paper_title"], chunk["authors"], chunk["source_url"], chunk["source_version"],
                    chunk["license_id"], chunk["license_url"], chunk["attribution"],
                )
                ordinals[document_id] += 1
                values = vector if "reciprocal" in chunk["text"].lower() else orthogonal
                embedding = (json.dumps(values), MODEL, Jsonb(DOCUMENT_CONFIG), text_hash, text_hash)
                cursor.execute(statement, (*row, *embedding))
            foreign_text = "crosscorpuscanary reciprocal rank fusion"
            foreign_hash = digest(foreign_text.encode())
            cursor.execute(statement, (
                "other-corpus", *row[1:4], foreign_text, *row[5:],
                json.dumps(vector), MODEL, Jsonb(DOCUMENT_CONFIG), foreign_hash, foreign_hash,
            ))
            config = RetrievalConfig(top_k=3, candidate_depth=5)
            for strategy in ("dense", "bm25", "hybrid"):
                result = asyncio.run(retrieve_snapshot(
                    cursor, "reciprocal rank fusion", CORPUS_ID, strategy, config, table, None, None,
                    query_embedder=mock_embed,
                ))
                matches = result["matches"]
                assert len(matches) == 3
                assert all(match["corpus_id"] == CORPUS_ID for match in matches)
                if strategy == "dense":
                    assert matches[0]["score"] == 1.0
                context, citations = build_context(matches, 12_000)
                for item in json.loads(context):
                    citation = citations[item["label"]]
                    original = chunks_by_id[citation.chunk_id]
                    assert citation.corpus_id == CORPUS_ID
                    assert citation.document_id == original["paper_id"]
                    assert citation.section_heading == original["section_heading"]
                    assert citation.paragraph_spans == original["paragraph_spans"]
                    assert item["text"] == original["text"]
                assert len(citations) == 3
                if strategy in ("bm25", "hybrid"):
                    assert matches[0]["document_id"] == "hybrid-retrieval-rrf"
            foreign = asyncio.run(retrieve_snapshot(
                cursor, "crosscorpuscanary", CORPUS_ID, "bm25", config, table, None, None,
            ))
            assert foreign["matches"] == []
        with connection.transaction(force_rollback=True), connection.cursor() as cursor:
            corpus = load_corpus(
                approved_output, CORPUS_ID, "production_eligible", cache=SOURCE.parent, rights=AUTHORIZATION,
            )
            assert persist_rows(cursor, corpus) == "inserted"
            assert persist_rows(cursor, corpus) == "unchanged"
            cursor.execute("SELECT count(*) FROM veriscope.production_chunks WHERE corpus_id = %s", (CORPUS_ID,))
            assert cursor.fetchone() == (32,)
    assert len(calls) == 2
