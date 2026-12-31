import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx2
import pytest
from google.genai import types

from pipeline import gemini_diagnostic as diagnostic


@pytest.mark.parametrize(
    ("values", "expected", "ok", "message"),
    [
        ([0.0, 1.0], 2, True, "dimensions=2"),
        ([1e-300], None, True, "dimensions=1"),
        ([1.0], 2, False, "dimensions=1; expected 2"),
        ([0.0, 0.0], 2, False, "nonzero norm"),
        ([float("nan")], 1, False, "finite numeric"),
        ([float("inf")], 1, False, "finite numeric"),
        (["1"], 1, False, "finite numeric"),
        ([True], 1, False, "finite numeric"),
    ],
)
def test_embedding_validation(values, expected, ok, message):
    embedding = types.ContentEmbedding.model_construct(values=values)
    response = types.EmbedContentResponse(embeddings=[embedding])
    passed, detail = diagnostic.embedding_result(response, expected)
    assert passed is ok
    assert message in detail


def test_missing_embedding():
    assert diagnostic.embedding_result(types.EmbedContentResponse(), 768) == (
        False, "dimensions=unknown; expected exactly one embedding"
    )


@pytest.mark.parametrize(
    ("text", "passed", "nonempty"),
    [
        (" VERISCOPE_OK\n", True, "yes"),
        ("unexpected response", False, "yes"),
        (" ", False, "no"),
        (None, False, "no"),
    ],
)
def test_generation_validation(text, passed, nonempty):
    ok, detail = diagnostic.generation_result(text)
    assert ok is passed
    assert detail == f"nonempty={nonempty}; expected_match={'yes' if passed else 'no'}"


def test_missing_key_never_creates_client(monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "ignored-key")
    client = monkeypatch_client(monkeypatch, pytest.fail)
    assert diagnostic.main(["embed"]) == 2
    assert client == []
    assert capsys.readouterr().err == "GEMINI_API_KEY is missing or empty.\n"


def monkeypatch_client(monkeypatch, handler):
    """Exercise the real SDK against a transport that cannot make network calls."""
    requests = []
    create_client = diagnostic.genai.Client
    monkeypatch.setenv("GOOGLE_GENAI_HTTP_CLIENT", "httpx2")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://ignored.invalid")

    def record(request):
        requests.append(request)
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == "dummy-test-key"
        return handler(request)

    def create(**kwargs):
        kwargs["http_options"].httpx_async_client = httpx2.AsyncClient(
            transport=httpx2.MockTransport(record)
        )
        return create_client(**kwargs)

    monkeypatch.setattr(diagnostic.genai, "Client", create)
    return requests


@pytest.mark.parametrize(
    ("argv", "model", "native"),
    [
        (["embed"], "gemini-embedding-2", False),
        (["embed", "--model", "models/gemini-embedding-001", "--native-dimensions"], "gemini-embedding-001", True),
    ],
)
def test_embedding_request(monkeypatch, capsys, argv, model, native):
    def respond(request):
        assert request.url.path == f"/v1beta/models/{model}:batchEmbedContents"
        (body,) = json.loads(request.content)["requests"]
        if native:
            assert "outputDimensionality" not in body
        else:
            assert body["outputDimensionality"] == 768
        values = [0.123456] * (3 if native else 768)
        return httpx2.Response(200, json={"embeddings": [{"values": values}]})

    requests = monkeypatch_client(monkeypatch, respond)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "ignored-key")
    assert diagnostic.main(argv) == 0
    assert len(requests) == 1
    output = capsys.readouterr().out
    assert f"dimensions={3 if native else 768}" in output
    assert "0.123456" not in output


def test_generation_request(monkeypatch, capsys):
    def respond(request):
        assert request.url.path == "/v1beta/models/gemini-3.5-flash-lite:generateContent"
        body = json.loads(request.content)
        assert body["generationConfig"]["maxOutputTokens"] == 128
        assert "VERISCOPE_OK" in body["contents"][0]["parts"][0]["text"]
        return httpx2.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": "VERISCOPE_OK"}]}}]}
        )

    requests = monkeypatch_client(monkeypatch, respond)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    assert diagnostic.main(["generate"]) == 0
    assert len(requests) == 1
    output = capsys.readouterr().out
    assert "nonempty=yes; expected_match=yes" in output
    assert "VERISCOPE_OK" not in output


def test_discovery_checks_exact_ids_and_operations(monkeypatch, capsys):
    def respond(request):
        assert request.method == "GET"
        name = request.url.path.removeprefix("/v1beta/")
        operation = "embedContent" if "embedding" in name else "generateContent"
        if name == "models/gemini-3.1-flash-lite":
            operation = "countTokens"
        if name == "models/gemini-embedding-001":
            name = "models/another-model"
        return httpx2.Response(200, json={"name": name, "supportedGenerationMethods": [operation]})

    requests = monkeypatch_client(monkeypatch, respond)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    assert diagnostic.main(["discover"]) == 1
    assert len(requests) == 4
    output = capsys.readouterr().out
    assert "gemini-embedding-2 PASS" in output
    assert "gemini-embedding-001 FAIL" in output
    assert "exact_id=no; embedContent=yes" in output
    assert "gemini-3.1-flash-lite FAIL" in output
    assert "exact_id=yes; generateContent=no" in output


@pytest.mark.parametrize(
    ("code", "reason", "message"),
    [
        (400, "API_KEY_INVALID", "authentication or project access denied"),
        (401, "", "authentication or project access denied"),
        (403, "", "authentication or project access denied"),
        (404, "", "model unavailable or operation unsupported"),
        (429, "", "rate limit or quota exceeded"),
        (504, "", "request timed out"),
    ],
)
def test_api_errors_are_sanitized_and_never_retried(monkeypatch, capsys, code, reason, message):
    def respond(request):
        return httpx2.Response(
            code, json={"error": {"message": "dummy-test-key", "details": [{"reason": reason}]}}
        )

    requests = monkeypatch_client(monkeypatch, respond)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    assert diagnostic.main(["generate"]) == 1
    assert len(requests) == 1
    output = capsys.readouterr().out
    assert "FAIL" in output and f"HTTP {code}: {message}" in output
    assert "dummy-test-key" not in output


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (httpx2.ConnectError("private URL"), "network or transport failure"),
        (httpx2.ReadTimeout("private URL"), "request timed out"),
    ],
)
def test_transport_errors_are_sanitized(capsys, error, message):
    models = SimpleNamespace(generate_content=AsyncMock(side_effect=error))
    assert not asyncio.run(diagnostic.check(models, "generate", "example-model"))
    output = capsys.readouterr().out
    assert message in output
    assert "private URL" not in output


def test_wall_clock_deadline(monkeypatch, capsys):
    async def stall(**kwargs):
        await asyncio.sleep(1)

    monkeypatch.setattr(diagnostic, "TIMEOUT_SECONDS", 0.01)
    models = SimpleNamespace(generate_content=stall)
    assert not asyncio.run(diagnostic.check(models, "generate", "example-model"))
    assert "request timed out" in capsys.readouterr().out
