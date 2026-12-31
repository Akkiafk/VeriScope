# VeriScope progress

## Phase 0 — Project foundation

| Item | Status | Evidence |
| --- | --- | --- |
| GitHub repository initialization and local clone | Completed | Local checkout contains the tracked README.md and LICENSE. The configured origin is [Akkiafk/VeriScope](https://github.com/Akkiafk/VeriScope). |
| Local development tools | Verified | macOS on Apple Silicon (arm64), Git 2.39.5, Node.js 24.15.0, npm 11.12.1, and Python 3.13.5 through `python3`. |
| Codex setup | Completed | The project owner reported that the extension was installed and read-only repository inspection succeeded. |
| Foundation documentation | Completed | The independent review approved the documentation with minor corrections. Commit `4b39e44` incorporates the corrections. |
| External service verification | Partial | Local Gemini Developer API access and authenticated Supabase session-pooler connectivity, vector storage, and rollback were verified. Vercel runtime checks are pending. |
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

## Phase 1.2 — Supabase and pgvector verification (completed)

- The project owner reported that the dedicated Supabase Free project `veriscope` in Mumbai (`ap-south-1`) runs PostgreSQL 17.12 with pgvector 0.8.2 in the `extensions` schema.
- In the SQL Editor, a single-statement CTE returned 768 dimensions for each synthetic vector. Relative to A = (1, 0, …), cosine distances for A, B = (0, 1, …), and C = (−1, 0, …) were `0, 1, 2` and similarities were `1, 0, −1`.
- Task #006 implements an external session-pooler diagnostic. It requires TLS, uses a 10-second connection timeout per address and a 5-second server statement timeout, reports PostgreSQL and pgvector versions, and verifies the extension schema. One transaction writes and reads three rows from a temporary `extensions.vector(768)` table. It checks row count, dimensions, component values, ranking, distances, and similarities with absolute tolerance `1e-6` for numeric comparisons. It rolls back and closes the connection before reporting success.
- Task #006 passed independent source review and the owner-run authenticated diagnostic. The owner also reported 67 offline tests passed (40 Supabase and 27 Gemini), `pip check` found no broken requirements, and `git diff --check` passed. Task #007 repeated those offline checks with the same results. Earlier dependency checks also passed on macOS ARM64 with Python 3.13.5, including the Psycopg 3.3.11 binary import and an offline requirements dry run.

### Authenticated diagnostic

The successful owner-run command, executed from the repository root, removed the inherited variable for that process so the diagnostic loaded the URI from the ignored root `.env`.

```sh
env -u SUPABASE_DB_URL .venv/bin/python -m pipeline.supabase_diagnostic
```

```text
Supabase PASS | TLS, PostgreSQL 17.12, pgvector 0.8.2 (extensions)
pgvector PASS | 3 stored vectors, 768 dimensions, cosine distances A=0 B=1 C=2, rollback
```

The first authenticated attempts stopped during URI validation. The owner identified unexpected characters, including an `@`, in the parsed hostname. Correcting the local connection configuration resolved the issue. Use the session pooler URI and percent-encode special characters in the password component, for example `@` as `%40`, `%` as `%25`, and `/` as `%2F`. Encode the raw password once before inserting it into the URI. [PostgreSQL connection URI documentation](https://www.postgresql.org/docs/17/libpq-connect.html#LIBPQ-CONNSTRING-URIS)

## Blockers and next checkpoint

- The cause of the earlier SQL Editor temporary-table error, SQLSTATE `42P01` (undefined table), remains unresolved.
- The local `sslmode=require` setting encrypts traffic and leaves server identity unverified. [PostgreSQL SSL modes](https://www.postgresql.org/docs/17/libpq-ssl.html#LIBPQ-SSL-PROTECTION)
- The next checkpoint is to verify Supabase and Gemini connectivity from the deployed Vercel server runtime. The production database schema and retrieval pipeline are unimplemented. Retrieval and generation quality remain unevaluated.
