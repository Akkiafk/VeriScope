import asyncio
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call

import httpx2
import pytest
from google import genai
from google.genai import errors, types

from pipeline import corpus_embed as embedding
from pipeline.tests.test_corpus_persist import pinned_fixture, qasper_bundle, rights


VECTOR = [0.125] * 768


@pytest.mark.parametrize("vector", [
    [1.0] * 767,
    [0.0] * 768,
    [1e-80] * 768,
    [1e40] * 768,
    [float("nan")] * 768,
    [float("inf")] * 768,
    ["0.5"] * 768,
    [True] * 768,
])
def test_invalid_vector(vector):
    with pytest.raises(embedding.EmbeddingError):
        embedding.validate_vector(vector)


def response(*, truncated=False):
    return types.EmbedContentResponse(embeddings=[
        types.ContentEmbedding(values=VECTOR, statistics=types.ContentEmbeddingStatistics(truncated=truncated)),
    ])


def test_provider_truncation_is_rejected_without_retry():
    models = SimpleNamespace(embed_content=AsyncMock(return_value=response(truncated=True)))
    budget = embedding.RequestBudget(20)
    with pytest.raises(embedding.EmbeddingError, match="truncated"):
        asyncio.run(embedding.embed(models, "Synthetic input", budget))
    assert budget.attempts == len(budget.latency_ms) == 1


def api_error(code, retry_after=None):
    headers = {"Retry-After": retry_after} if retry_after else {}
    return errors.APIError(code, {"error": {"message": "private provider details"}},
                           httpx2.Response(code, headers=headers))


@pytest.mark.parametrize(("failure", "budget_limit", "calls", "delays", "outcome"), [
    (api_error(429, "2"), 3, 3, [2, 2], "unavailable"),
    (api_error(429, "120"), 20, 1, [], "unavailable"),
    (api_error(503), 2, 2, [1], "budget was exhausted"),
    (api_error(403), 20, 1, [], "rejected"),
    (httpx2.ConnectError("private transport details"), 4, 3, [1, 2], "unavailable"),
])
def test_retry_and_request_budget(monkeypatch, failure, budget_limit, calls, delays, outcome):
    sleep = AsyncMock()
    monkeypatch.setattr(embedding.asyncio, "sleep", sleep)
    models = SimpleNamespace(embed_content=AsyncMock(side_effect=failure))
    budget = embedding.RequestBudget(budget_limit)
    with pytest.raises(embedding.EmbeddingError, match=outcome) as caught:
        asyncio.run(embedding.embed(models, "Synthetic input", budget))
    assert "private" not in str(caught.value)
    assert budget.attempts == len(budget.latency_ms) == models.embed_content.await_count == calls
    assert sleep.await_args_list == [call(delay) for delay in delays]


def test_pacing_applies_to_retries_and_successive_inputs(monkeypatch):
    now = 0.0
    starts = []

    async def sleep(seconds):
        nonlocal now
        now += seconds

    async def send():
        starts.append(now)
        if len(starts) == 1:
            raise TimeoutError
        return "ok"

    monkeypatch.setattr(embedding, "perf_counter", lambda: now)
    monkeypatch.setattr(embedding.asyncio, "sleep", sleep)
    budget = embedding.RequestBudget(3, min_interval_seconds=3)
    assert asyncio.run(embedding.gemini_request(send, budget, operation="embedding")) == "ok"
    assert asyncio.run(embedding.gemini_request(send, budget, operation="embedding")) == "ok"
    with pytest.raises(embedding.BudgetExhausted):
        asyncio.run(embedding.gemini_request(send, budget, operation="embedding"))
    assert starts == [0, 3, 6]
    assert (budget.attempts, budget.retries) == (3, 1)


def test_sdk_request_shape_and_one_http_request_per_attempt(monkeypatch):
    monkeypatch.setenv("GOOGLE_GENAI_HTTP_CLIENT", "httpx2")
    monkeypatch.setattr(embedding.asyncio, "sleep", AsyncMock())
    requests = []

    def handle(request):
        assert str(request.url) == (
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-2:batchEmbedContents"
        )
        (payload,) = json.loads(request.content)["requests"]
        assert "taskType" not in payload and "title" not in payload
        assert payload["outputDimensionality"] == 768
        requests.append(payload["content"]["parts"][0]["text"])
        if len(requests) == 1:
            return httpx2.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}})
        return httpx2.Response(200, json={"embeddings": [{"values": VECTOR}]})

    async def run():
        options = embedding.gemini_http_options()
        options.httpx_async_client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
        with genai.Client(api_key="test-only", vertexai=False, http_options=options) as client:
            async with client.aio as async_client:
                budget = embedding.RequestBudget(3)
                for prompt in ("title: Test | text: Synthetic passage", "task: search result | query: Synthetic query"):
                    assert await embedding.embed(async_client.models, prompt, budget) == VECTOR
                assert budget.attempts == 3

    asyncio.run(run())
    assert requests == [
        "title: Test | text: Synthetic passage",
        "title: Test | text: Synthetic passage",
        "task: search result | query: Synthetic query",
    ]


@pytest.fixture
def stored_fixture():
    return embedding.built_in_fixture("fixture-embedding-test")


def database_mock(stored_fixture, states):
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    chunks = {row[1]: row for row in stored_fixture.chunks}
    cursor.fetchall.return_value = list(states.items())
    cursor.rowcount = 1

    def execute(query, params=None):
        if isinstance(query, str) and "UPDATE veriscope.chunks" in query:
            which = params[-1]
            assert params[1] == embedding.MODEL
            assert params[2].obj == embedding.DOCUMENT_CONFIG
            assert json.loads(params[0]) == VECTOR
            states[which] = "valid"
        if isinstance(query, embedding.sql.Composed) and "CASE" in query.as_string():
            if len(params) == 4:
                cursor.fetchone.return_value = (states[params[-1]],)
            else:
                cursor.fetchall.return_value = list(states.items())
        query_text = query if isinstance(query, str) else query.as_string()
        if 'FROM "veriscope"."corpora"' in query_text:
            cursor.fetchone.return_value = stored_fixture.corpus
        elif 'FROM "veriscope"."documents"' in query_text:
            cursor.fetchone.return_value = stored_fixture.documents[0]
        elif 'FROM "veriscope"."chunks"' in query_text and "FOR UPDATE" in query_text:
            cursor.fetchone.return_value = chunks[params[-1]]

    cursor.execute.side_effect = execute
    return connection


def test_stale_missing_and_valid_then_resume(monkeypatch, stored_fixture):
    chunk_ids = sorted(row[1] for row in stored_fixture.chunks)
    states = dict(zip(chunk_ids, ("stale", "missing", "valid")))
    connection = database_mock(stored_fixture, states)
    monkeypatch.setattr(embedding, "verify_corpus", MagicMock())
    models = SimpleNamespace(embed_content=AsyncMock(return_value=response()))
    counts = embedding.RunCounts()
    with pytest.raises(embedding.BudgetExhausted):
        asyncio.run(embedding.embed_corpus(connection, stored_fixture, models, embedding.RequestBudget(1), counts))
    assert counts == embedding.RunCounts(valid=1, stale=1, missing=1, stored=1)
    assert states[chunk_ids[0]] == "valid"

    counts = embedding.RunCounts()
    asyncio.run(embedding.embed_corpus(connection, stored_fixture, models, embedding.RequestBudget(20), counts))
    assert counts == embedding.RunCounts(valid=2, missing=1, stored=1)
    counts = embedding.RunCounts()
    asyncio.run(embedding.embed_corpus(connection, stored_fixture, models, embedding.RequestBudget(20), counts))
    assert counts == embedding.RunCounts(valid=3)
    assert models.embed_content.await_count == 2


def test_dry_run_reads_state_without_writes(monkeypatch, stored_fixture):
    states = dict(zip((row[1] for row in stored_fixture.chunks), ("valid", "missing", "stale")))
    connection = database_mock(stored_fixture, states)
    monkeypatch.setattr(embedding, "verify_corpus", MagicMock())
    counts = embedding.RunCounts()
    budget = embedding.RequestBudget(20)
    asyncio.run(embedding.embed_corpus(connection, stored_fixture, None, budget, counts))
    assert counts == embedding.RunCounts(valid=1, stale=1, missing=1)
    assert budget.attempts == 0
    cursor = connection.cursor.return_value.__enter__.return_value
    assert all("UPDATE" not in str(item.args[0]) for item in cursor.execute.call_args_list)


@pytest.mark.parametrize("change", ["fixture text", "stored corpus metadata"])
def test_fixture_rights_fail_before_provider(monkeypatch, stored_fixture, change):
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (*stored_fixture.corpus[:-1], {})
    if change == "fixture text":
        chunk, *rest = stored_fixture.chunks
        tampered_chunk = (*chunk[:4], "Unknown third-party content", *chunk[5:])
        stored_fixture = replace(stored_fixture, chunks=(tampered_chunk, *rest))
    models = SimpleNamespace(embed_content=AsyncMock())
    budget = embedding.RequestBudget(20)
    with pytest.raises(embedding.EmbeddingError):
        asyncio.run(embedding.embed_corpus(connection, stored_fixture, models, budget, embedding.RunCounts()))
    models.embed_content.assert_not_awaited()
    assert budget.attempts == 0


def test_changed_rights_or_text_during_run_fails_before_provider(monkeypatch, stored_fixture):
    states = dict.fromkeys((row[1] for row in stored_fixture.chunks), "missing")
    connection = database_mock(stored_fixture, states)
    monkeypatch.setattr(embedding, "verify_corpus", MagicMock())
    cursor = connection.cursor.return_value.__enter__.return_value
    execute = cursor.execute.side_effect

    def revoke_on_lock(query, params=None):
        execute(query, params)
        if isinstance(query, embedding.sql.Composed) and 'FROM "veriscope"."documents"' in query.as_string():
            cursor.fetchone.return_value = None

    cursor.execute.side_effect = revoke_on_lock
    models = SimpleNamespace(embed_content=AsyncMock())
    with pytest.raises(embedding.EmbeddingError, match="permissions changed"):
        asyncio.run(embedding.embed_corpus(connection, stored_fixture, models,
                                           embedding.RequestBudget(20), embedding.RunCounts()))
    models.embed_content.assert_not_awaited()


def test_production_clearance_replayed_before_opening_database(monkeypatch, qasper_bundle):
    path, cache, rights_path = qasper_bundle
    review = json.loads(rights_path.read_bytes())
    for paper in review["papers"]:
        paper["approved_uses"]["gemini_processing"] = False
    rights_path.write_text(json.dumps(review))
    monkeypatch.setattr(embedding, "connection_config", lambda _: {})
    monkeypatch.setattr(embedding, "open_database", lambda _: pytest.fail("opened database for uncleared papers"))
    assert embedding.main([
        "--project-ref", "test", "embed", "--corpus-id", "prod", "--input", str(path),
        "--cache", str(cache), "--rights", str(rights_path),
    ]) == 1
