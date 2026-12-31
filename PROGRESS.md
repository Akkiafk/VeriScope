# VeriScope progress

## Phase 0 — Project foundation

| Item | Status | Evidence |
| --- | --- | --- |
| GitHub repository initialization and local clone | Completed | Local checkout contains the tracked README.md and LICENSE. The configured origin is [Akkiafk/VeriScope](https://github.com/Akkiafk/VeriScope). |
| Local development tools | Verified | macOS on Apple Silicon (arm64), Git 2.39.5, Node.js 24.15.0, npm 11.12.1, and Python 3.13.5 through `python3`. |
| Codex setup | Completed | The project owner reported that the extension was installed and read-only repository inspection succeeded. |
| Foundation documentation | Completed | The independent review approved the documentation with minor corrections. Commit `4b39e44` incorporates the corrections. |
| External service verification | Partial | Gemini Developer API access was verified locally in Phase 1.1. Supabase, pgvector, and Vercel verification are pending. |
| Application deployment | Pending | The Vercel application and deployed smoke checks are pending. |

- The working tree was clean on `main` at foundation commit `4b39e44` before Phase 1.1 changes.
- The original January 2, 2027 deadline is flexible.

## Phase 1.1 — Gemini API verification (completed)

- The diagnostic uses `google-genai==3.12.0` and the Gemini Developer API `v1beta`. Model discovery queries each exact candidate ID and checks the advertised `embedContent` or `generateContent` operation. The SDK sends one input via `batchEmbedContents` for the embedding smoke test. Each request has a 20-second deadline and one attempt. [Google Models API](https://aistudio.google.com/api-reference/models/get-model), [Google Gen AI SDK](https://googleapis.github.io/python-genai/)
- Task #004 passed independent source code review. On December 31, 2026, the project owner ran authenticated discovery and smoke tests from their terminal against the dedicated VeriScope free-tier project and unset `GEMINI_API_KEY` afterward.
- Final offline checks passed on macOS with Python 3.13.5. All 27 Pytest cases passed, including the SDK checks with a mock transport. `pip check` and an offline requirements dry run confirmed the installed pins, including `httpx2==2.18.4`. The Git whitespace and change-set credential and artifact checks passed.

### Authenticated model discovery

| Model ID | Status | Latency (ms) | Exact ID | Advertised operation |
| --- | --- | ---: | --- | --- |
| `gemini-embedding-2` | PASS | 221 | Yes | `embedContent=yes` |
| `gemini-embedding-001` | PASS | 978 | Yes | `embedContent=yes` |
| `gemini-3.5-flash-lite` | PASS | 134 | Yes | `generateContent=yes` |
| `gemini-3.1-flash-lite` | PASS | 136 | Yes | `generateContent=yes` |

### Live inference smoke tests

| Check | Model ID | Status | Latency (ms) | Response validation |
| --- | --- | --- | ---: | --- |
| Embedding | `gemini-embedding-2` | PASS | 873 | 768 dimensions |
| Generation | `gemini-3.5-flash-lite` | PASS | 2883 | `nonempty=yes`, `expected_match=yes` |

Each latency is a single-request smoke measurement. The two models that passed the inference checks are the [initial selections](DECISIONS.md#adr-006--initial-gemini-models), subject to evaluation. The alternatives have discovery evidence only. Performance benchmarks, model quality, and retrieval quality remain unverified.

### Observed free-tier limits

The project owner observed these limits in Google AI Studio on December 31, 2026. Sustained quota behavior and production rate limiting remain unverified.

| Model ID | Requests/min | Tokens/min | Requests/day |
| --- | ---: | ---: | ---: |
| `gemini-3.5-flash-lite` | 15 | 250,000 | 500 |
| `gemini-3.1-flash-lite` | 15 | 250,000 | 500 |
| `gemini-embedding-2` | 100 | 30,000 | 1,000 |
| `gemini-embedding-001` | 100 | 30,000 | 1,000 |

## Blockers and next checkpoint

- Phase 1.2 is the next checkpoint for Supabase and pgvector verification, including 768-dimensional vectors and the proposed cosine similarity metric.
- Vercel access and Gemini connectivity from the deployed server runtime still need verification before the connected deployment milestone is complete.
