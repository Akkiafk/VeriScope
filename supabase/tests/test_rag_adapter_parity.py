import json
from pathlib import Path

import pytest

from pipeline.corpus_retrieve import fuse, rank_bm25, tokenize
from pipeline.grounded_answer import build_context, parse_answer
from pipeline.tests.test_grounded_answer import response


def test_web_fixture_matches_python_reference():
    path = Path(__file__).resolve().parents[2] / "apps/web/tests/fixtures/rag-parity.json"
    fixture = json.loads(path.read_text())
    passages, distances = fixture["passages"], fixture["distances"]
    dense = [{**row, "score": 1 - distances[row["chunk_id"]]} for row in
             sorted(passages, key=lambda row: (distances[row["chunk_id"]], row["chunk_id"]))]
    lexical = rank_bm25(passages, fixture["question"], 20, 1.5, 0.75)
    hybrid = fuse(dense, lexical, 5, 60)
    assert tokenize(fixture["token_input"]) == fixture["tokens"]
    for strategy, ranking in (("dense", dense), ("bm25", lexical), ("hybrid", hybrid)):
        expected = fixture["rankings"][strategy]
        assert [row["chunk_id"] for row in ranking] == [row["chunk_id"] for row in expected]
        assert [row["score"] for row in ranking] == pytest.approx([row["score"] for row in expected])
        if strategy == "hybrid":
            for component in ("dense_rank", "bm25_rank"):
                assert [row[component] for row in ranking] == [row[component] for row in expected]
    evidence, context = build_context(dense, fixture["budget"])
    assert evidence == fixture["evidence"]
    status, answer, citations = parse_answer(response(fixture["raw"]), context)
    assert fixture["answer"] == dict(status=status, answer=answer, citations=[
        dict(label=citation.label, chunk_id=citation.chunk_id) for citation in citations
    ])
