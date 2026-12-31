# VeriScope progress

## Phase 0 — Project foundation

| Item | Status | Evidence |
| --- | --- | --- |
| GitHub repository initialization and local clone | Completed | Local checkout contains the tracked README.md and LICENSE. The configured origin is [Akkiafk/VeriScope](https://github.com/Akkiafk/VeriScope). |
| Local development tools | Verified | macOS on Apple Silicon (arm64), Git 2.39.5, Node.js 24.15.0, npm 11.12.1, and Python 3.13.5 through `python3`. |
| Codex setup | Completed | The project owner reported that the extension was installed and read-only repository inspection succeeded. |
| Foundation documentation | Completed | The independent review approved the documentation with minor corrections. Commit `4b39e44` incorporates the corrections. |
| External service verification | Partial | Local Gemini Developer API access and authenticated Supabase session-pooler connectivity, vector storage, and rollback were verified. The owner confirmed Vercel Hobby access. Deployed runtime checks are pending. |
| Application deployment | Pending | Task #008 established the local Next.js foundation. Vercel deployment and deployed smoke checks are pending. |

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

## Phase 1.3 — Vercel application foundation (in progress)

- For Task #008, the project owner confirmed an existing Vercel Hobby account, GitHub integration, and a previously deployed YouTube RAG project. The owner observed the following account usage in the Vercel dashboard.

| Meter | Observed usage | Dashboard allowance |
| --- | --- | --- |
| CDN requests | 65 | 1 million |
| Deployment storage | 260.17 kB | 10 GB |
| Fast data transfer | 1.49 MB | 100 GB |

- Task #008 started from a clean `main` at `0c0a1cd`. The new `apps/web/` application serves a responsive VeriScope landing page and `GET /api/health` on the Node.js runtime. The health route returns HTTP 200 with `{"status":"ok"}`. It exercises the application process alone. The npm manifest and lockfile pin the app stack, and the Git ignore rules cover environment files, dependencies, and generated build and type outputs.
- The local toolchain is Node.js 24.15.0 and npm 11.12.1. The manifest selects Node.js `24.x`, which Vercel supports for builds and functions. Vercel manages minor and patch versions. [Vercel Node.js versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions)
- Direct dependencies are Next.js 16.5.3, React 19.3.1, and React DOM 19.3.1. Development dependencies are TypeScript 6.0.3, Tailwind CSS 4.3.5, `@tailwindcss/postcss` 4.3.5, PostCSS 8.5.35, ESLint 10.17.0, `@eslint/js` 10.0.1, `@next/eslint-plugin-next` 16.5.3, `typescript-eslint` 8.79.0, `@types/node` 24.19.5, `@types/react` 19.3.4, and `@types/react-dom` 19.3.0.

### Task #008 local verification

Run npm commands from `apps/web/` and Python and Git commands from the repository root.

| Check | Result |
| --- | --- |
| `npm install` | Passed with registry access. npm reported zero vulnerabilities in the final install. |
| `npm ci --offline --no-audit` | Passed using the populated npm cache. Lockfile v3 matched the manifest and includes Linux x64 native package entries. |
| `npm run lint` | Passed with zero errors or warnings. |
| `npm run typecheck` | Passed after generating Next.js route types. |
| `npm run build` | Passed with webpack. The build prerendered `/` and emitted `/api/health` as a server route. |
| `npm run start -- --hostname 127.0.0.1 --port 60097` and local HTTP GET `/` | Passed with HTTP 200. The response included the branding, title, description, status, viewport metadata, and stylesheet with the responsive rule. |
| Local HTTP GET `/api/health` against the same production server | Passed with HTTP 200, `application/json`, and `{"status":"ok"}`. The response omitted the framework header. |
| `.venv/bin/python -m pytest -q pipeline/tests` | Passed all 67 offline tests on Python 3.13.5. |
| `git diff --check`, `git check-ignore`, and `git status --short` | Whitespace and ignore checks passed. Git status listed the app source, configurations, lockfile, and documentation and ignore-rule changes. |

The first install could not resolve the npm registry from the sandbox. An approved network retry resolved that. The initial ESLint 9 install reported end-of-life status, and an in-place upgrade hit npm peer resolution errors. A clean install of the final ESLint 10 setup passed. Turbopack could not bind its PostCSS worker socket, so the app uses Next.js's built-in webpack mode. Local HTTP smoke tests passed once loopback access was approved.

### Tasks #009 and #010 — React lint review and remediation

- Task #009 requested changes because the flat ESLint configuration enabled 22 Next.js and 20 TypeScript rules with zero React or React Hooks rules. Task #010 added `eslint-plugin-react-x@5.30.10` and `eslint-plugin-react-hooks@7.1.1`. Published metadata declared React X peers of `*` for ESLint and TypeScript and Node.js `>=20.19.0`. React Hooks declared an ESLint range including `^10.0.0` and Node.js `>=18`. The strict install and clean install succeeded on Node.js 24.15.0 and ESLint 10.17.0. Existing locked package versions were preserved.
- Effective configuration for both `app/page.tsx` and `app/api/health/route.ts` enabled 22 Next.js, 20 TypeScript, 35 React X, and 2 React Hooks rules. In-memory probes reported errors for conditional hooks, explicit `any`, and missing React list keys. They reported warnings for missing effect dependencies and raw `img` usage. Valid JSX with the automatic runtime produced zero diagnostics.
- `npm ci` with the populated offline cache and strict peer checks, `npm ls --all`, `npm run lint`, `npm run typecheck`, and the webpack production build passed. Production HTTP smoke tests returned 200 for the homepage and 200 with JSON `{"status":"ok"}` for `/api/health`. All 67 Python offline tests passed. Git whitespace checks passed and status showed the expected uncommitted application and documentation changes.

## Blockers and next checkpoint

- The cause of the earlier SQL Editor temporary-table error, SQLSTATE `42P01` (undefined table), remains unresolved.
- The local `sslmode=require` setting encrypts traffic and leaves server identity unverified. [PostgreSQL SSL modes](https://www.postgresql.org/docs/17/libpq-ssl.html#LIBPQ-SSL-PROTECTION)
- Checkpoint 1.3 remains open. After owner review, deploy with the Vercel project root set to `apps/web/` and verify the build, homepage, health route, and runtime there. Then run bounded, protected Supabase and Gemini smoke checks. VeriScope deployment behavior, service connectivity from Vercel, and sustained quota behavior remain unverified.
