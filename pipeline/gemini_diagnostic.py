"""Verify Gemini Developer API model metadata and run isolated smoke tests."""

import argparse
import asyncio
import logging
import math
import os
import re
import sys
from time import perf_counter

import httpx2
from google import genai
from google.genai import errors, types
from google.genai.models import AsyncModels


GENERATION_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
EMBEDDING_MODELS = ("gemini-embedding-2", "gemini-embedding-001")
OPERATIONS = {"embed": "embedContent", "generate": "generateContent"}
TIMEOUT_SECONDS = 20
EMBEDDING_DIMENSIONS = 768
EXPECTED_TEXT = "VERISCOPE_OK"


def model_id(value: str) -> str:
    value = value.removeprefix("models/")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,127}", value):
        raise argparse.ArgumentTypeError("Expected a Gemini model ID such as gemini-embedding-2.")
    return value


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    discover = commands.add_parser("discover", help="Check candidate model IDs and operations")
    discover.add_argument("--embedding-model", type=model_id, help="Check only this embedding candidate")
    discover.add_argument("--generation-model", type=model_id, help="Check only this generation candidate")
    embed = commands.add_parser("embed", help="Run one text embedding request")
    embed.add_argument("--model", type=model_id, default=EMBEDDING_MODELS[0])
    embed.add_argument("--native-dimensions", action="store_true", help="Omit the 768-dimension request")
    generate = commands.add_parser("generate", help="Run one text generation request")
    generate.add_argument("--model", type=model_id, default=GENERATION_MODELS[0])
    return parser.parse_args(argv)


def embedding_result(response: types.EmbedContentResponse, expected: int | None) -> tuple[bool, str]:
    embeddings = response.embeddings or []
    if len(embeddings) != 1:
        return False, "dimensions=unknown; expected exactly one embedding"
    values = embeddings[0].values or []
    dimensions = f"dimensions={len(values)}"
    if expected is not None and len(values) != expected:
        return False, f"{dimensions}; expected {expected}"
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
        return False, f"{dimensions}; expected finite numeric values"
    # A finite vector has nonzero norm exactly when at least one component is nonzero.
    if not any(values):
        return False, f"{dimensions}; expected nonzero norm"
    return True, dimensions


def generation_result(text: str | None) -> tuple[bool, str]:
    cleaned = (text or "").strip()
    if not cleaned:
        return False, "nonempty=no; expected_match=no"
    matches = cleaned == EXPECTED_TEXT
    return matches, f"nonempty=yes; expected_match={'yes' if matches else 'no'}"


def api_error_message(exc: errors.APIError) -> str:
    code = exc.code
    # Google can report an invalid or restricted API key as HTTP 400.
    payload = exc.details if isinstance(exc.details, dict) else {}
    error = payload.get("error", payload)
    details = error.get("details") if isinstance(error, dict) else None
    key_error = isinstance(details, list) and any(
        isinstance(detail, dict)
        and isinstance(detail.get("reason"), str)
        and detail["reason"].startswith("API_KEY_")
        for detail in details
    )
    if code in (401, 403) or exc.status == "UNAUTHENTICATED" or key_error:
        return f"HTTP {code}: authentication or project access denied"
    if code == 404:
        return "HTTP 404: model unavailable or operation unsupported"
    if code in (408, 504):
        return f"HTTP {code}: request timed out"
    if code == 429:
        return "HTTP 429: rate limit or quota exceeded"
    if code == 400:
        return "HTTP 400: request rejected; check model support and request settings"
    return f"HTTP {code}: Gemini API request failed"


async def check(
    models: AsyncModels,
    command: str,
    model: str,
    *,
    operation: str = "",
    native: bool = False,
) -> bool:
    started = perf_counter()
    ok = False
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            if command == "discover":
                info = await models.get(model=model)
                exact_id = (info.name or "").removeprefix("models/") == model
                supported = operation in (info.supported_actions or [])
                ok = exact_id and supported
                detail = f"exact_id={'yes' if exact_id else 'no'}; {operation}={'yes' if supported else 'no'}"
            elif command == "embed":
                expected = None if native else EMBEDDING_DIMENSIONS
                response = await models.embed_content(
                    model=model,
                    contents="VeriScope Gemini API connectivity check.",
                    config=types.EmbedContentConfig(output_dimensionality=expected),
                )
                ok, detail = embedding_result(response, expected)
            else:
                response = await models.generate_content(
                    model=model,
                    contents=f"Reply with exactly {EXPECTED_TEXT} and nothing else.",
                    config=types.GenerateContentConfig(max_output_tokens=128),
                )
                ok, detail = generation_result(response.text)
    except errors.APIError as exc:
        detail = api_error_message(exc)
    except (TimeoutError, httpx2.TimeoutException):
        detail = "request timed out"
    except (httpx2.RequestError, OSError):
        detail = "network or transport failure"
    except ValueError:
        detail = "SDK rejected the request or response"

    elapsed_ms = (perf_counter() - started) * 1000
    print(f"{command} {model} {'PASS' if ok else 'FAIL'} {elapsed_ms:.0f} ms | {detail}")
    return ok


def gemini_http_options() -> types.HttpOptions:
    return types.HttpOptions(
        api_version="v1beta",
        base_url="https://generativelanguage.googleapis.com",
        timeout=TIMEOUT_SECONDS * 1000,
        retry_options=types.HttpRetryOptions(attempts=1),
        async_client_args={"follow_redirects": False, "trust_env": False},
    )


async def run(args: argparse.Namespace, api_key: str) -> bool:
    with genai.Client(api_key=api_key, vertexai=False, http_options=gemini_http_options()) as client:
        async with client.aio as async_client:
            models = async_client.models
            if args.command == "discover":
                embeddings = (args.embedding_model,) if args.embedding_model else EMBEDDING_MODELS
                generation = (args.generation_model,) if args.generation_model else GENERATION_MODELS
                results = [
                    await check(models, "discover", model, operation=OPERATIONS[operation])
                    for operation, candidates in (("embed", embeddings), ("generate", generation))
                    for model in candidates
                ]
                return all(results)
            return await check(
                models, args.command, args.model, native=getattr(args, "native_dimensions", False)
            )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("GEMINI_API_KEY is missing or empty.", file=sys.stderr)
        return 2
    try:
        return 0 if asyncio.run(run(args, api_key)) else 1
    except Exception:
        # SDK setup or other unexpected exceptions may contain request details.
        print("Gemini diagnostic failed unexpectedly.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
