# VeriScope progress

## Phase 0 — Project foundation

| Item | Status | Evidence |
| --- | --- | --- |
| GitHub repository initialization and local clone | Completed | Local checkout contains the tracked README.md and LICENSE. The configured origin is [Akkiafk/VeriScope](https://github.com/Akkiafk/VeriScope). |
| Local development tools | Verified | macOS on Apple Silicon (arm64), Git 2.39.5, Node.js 24.15.0, npm 11.12.1, and Python 3.13.5 through `python3`. |
| Codex setup | Completed | The project owner reported that the extension was installed and read-only repository inspection succeeded. |
| Foundation documentation | Completed | The independent review approved the documentation with minor corrections. Commit `4b39e44` incorporates the corrections. |
| External service verification | Completed | Local Gemini Developer API access and authenticated Supabase session-pooler connectivity, vector storage, and rollback were verified. The owner confirmed deployed service connectivity in Phase 1.3. |
| Initial public application deployment | Completed | The owner confirmed the initial Vercel deployment, homepage and public health check. The owner later verified the authenticated deployed probes in Phase 1.3. |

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

## Phase 1.3 — Vercel application foundation (completed)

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

### Task #012 and checkpoint 1.3.4

The owner confirmed the initial deployment of `Akkiafk/VeriScope` to the `veriscope` Vercel Hobby project, using the Next.js preset and root `apps/web`. The initial deployment finished in 33 seconds. The Vercel Node.js setting initially displayed 26.x. The owner selected 24.x, saved the setting and redeployed. After redeployment, the homepage returned HTTP 200 and `GET /api/health` returned HTTP 200 with `application/json`, exact body `{"status":"ok"}`, and Vercel cache `MISS`. These are owner-confirmed observations. Later production function logs confirmed Node.js 24.x. [Public VeriScope deployment](https://veriscope-ochre.vercel.app/)

- Implementation started from clean `main` at `446fc54`, with Task #011 as the handoff baseline.
- The temporary diagnostics route checks Gemini v1beta and the Supabase transaction pooler. Runtime metadata and sanitized probe results are available after authentication. The database uses `pg@8.23.1` with `@types/pg@8.23.1`. The existing Python session-pooler diagnostic and public health route are unchanged. [Diagnostic architecture](DECISIONS.md#adr-010--temporary-deployed-connectivity-diagnostic)

### Task #012 offline verification

Run web commands from `apps/web/` and Python and Git commands from the repository root. Verification used Node.js 24.15.0 and npm 11.12.1 on macOS.

| Check | Observed result |
| --- | --- |
| `npm ci --strict-peer-deps` and `npm ls --all` | Passed with registry access. npm reported zero vulnerabilities. The offline clean install attempt lacked the existing `zod@4.6.7` tarball in cache. |
| `npm test` | 32 offline diagnostic tests passed. Node emitted its module type autodetection warning for the TypeScript test file. |
| `npm run lint` and `npm run typecheck` | Passed. |
| `npm run build` | Passed using webpack. The build emitted both API routes as dynamic routes. |
| Loopback production HTTP smoke checks | Public health returned 200, `application/json`, and exact body `{"status":"ok"}`. The diagnostic returned 404 when disabled, 401 for missing and invalid bearer tokens, 503 for authenticated requests with missing service config, and 400 for an authenticated request with a JSON body. All diagnostic responses included `Cache-Control: no-store`. No real service credentials were used. |
| `.venv/bin/python -m pytest -q pipeline/tests` | All 67 offline tests passed. |
| `git diff --check` and `git status --short` | Whitespace check passed. Status listed only Task #012 application, test, template, and documentation changes. |

The loopback runtime check exposed that Next.js can represent an empty POST as a stream. The handler now checks for end of stream with a one-second deadline, and the production smoke checks passed on retry.

### Tasks #013 and #014 — Independent review and corrections

- Task #013 independently reviewed the route, provider integrations, and Vercel lifecycle and returned **APPROVE WITH MINOR ISSUES**. It approved committing and deploying with diagnostics disabled and real credentials unset.
- Task #014 keeps the per-instance guard held until both probes settle, including when one rejects unexpectedly. That path returns a sanitized 502. Gemini generation now requires `finishReason: "STOP"` and the expected text. Two regression tests reproduced the findings before the fixes.
- Accept the missing `no-store` header on framework-generated unsupported-method responses because they expose no diagnostic data and cannot invoke providers. Defer the Node.js `MODULE_TYPELESS_PACKAGE_JSON` warning from the offline test runner. The guard limits overlap within one warm instance. Multiple instances or deployments can run probes concurrently.
- Task #014 local verification passed all 34 web tests and all 67 Python offline tests. ESLint, TypeScript type checking, the production webpack build, and Git whitespace checks passed. The build used disabled diagnostics and empty credential values. Git status showed the expected uncommitted Task #012 and #014 work.

### Temporary configuration validation logging

- The owner reported that deployed commit `b46a962` returns HTTP 401 for an unauthenticated POST and HTTP 503 with `{"status":"unavailable"}` for an authenticated POST.
- For an authenticated, valid POST with invalid configuration, the troubleshooting revision emitted `diagnostics_config_invalid` and a fixed identifier for the first failed check. The final repository cleanup removes this instrumentation.
- Local verification passed all 48 web tests, ESLint, TypeScript checking, and the webpack production build on Node.js 24.15.0. The test runner emitted its existing module-type warning. A loopback production smoke test with synthetic values returned 401 and 503 with all three `no-store` headers and emitted only `diagnostics_config_invalid DB_URL_INVALID_PORT` for the authenticated request. The captured server output contained none of the synthetic secrets.

### Gemini credential validation fix

- The owner confirmed that production diagnostics returned HTTP 503 and logged `GEMINI_API_KEY_INVALID_FORMAT` on Node.js 24.x. The 53-character Google AI Studio key had no whitespace and failed the old regex locally. A direct authenticated request using the same key returned HTTP 200 from Google's `v1beta/models` endpoint. The local character allowlist rejected the credential before either service probe ran.
- The diagnostic now requires a nonempty key and rejects whitespace, control characters, and characters outside Fetch's header byte range. It passes the original key in `x-goog-api-key` to both fixed Google HTTPS endpoints with redirects blocked. Google determines credential validity. The synthetic punctuation regression returned HTTP 503 before the fix and passed afterward, verifying exact header values for both probes. Unsafe synthetic values returned sanitized 503 responses before either probe ran.
- Local verification on Node.js 24.15.0 passed all 57 web tests, ESLint, TypeScript checking, the webpack production build, and `git diff --check`. The test runner emitted its existing module-type warning. The owner subsequently verified the corrected diagnostic in production.

### Owner-provided production evidence

The project owner reported the following production results. Codex ran offline checks only. Each reported latency is a single-request smoke measurement. Sustained performance remains unmeasured.

| Check | Owner-reported result |
| --- | --- |
| Authenticated diagnostic | HTTP 200, `status: "pass"` |
| Vercel function | Node.js v24.24.0, region `iad1` |
| Gemini embedding | PASS, 316 ms, 768 dimensions |
| Gemini generation | PASS, 893 ms |
| Supabase | PASS, 2219 ms, PostgreSQL 17.12, pgvector 0.8.2 in the `extensions` schema, 768 dimensions |
| Diagnostic environment | All five temporary Vercel variables removed, followed by a clean production redeployment |
| Older deployments | Eight potentially credential-bearing deployments deleted. The owner confirmed that their URLs return `DEPLOYMENT_NOT_FOUND`. |
| Final public health GET | HTTP 200, exact body `{"status":"ok"}` |
| Final unauthenticated diagnostic POST | HTTP 404, exact body `{"status":"unavailable"}`, with `no-store` cache protection |

### Final repository cleanup

Removed the configuration warning and its reason-code machinery. Offline tests retain coverage for invalid configuration, generic no-store responses, absence of logs and provider calls, and exact forwarding of header-safe Gemini keys. The owner-provided production evidence predates this repository change.

Verification used Node.js 24.15.0, npm 11.12.1, and Python 3.13.5. Tests, lint, typecheck, and build ran from an isolated copy of tracked files with service configuration unset.

| Check | Result |
| --- | --- |
| `npm test` | All 57 offline web tests passed. Node emitted the existing module-type warning. |
| `.venv/bin/python -m pytest -q` | All 67 offline Python tests passed. |
| `npm run lint` | Passed with zero warnings. |
| `npm run typecheck` | Passed. |
| `npm run build` | Production webpack build passed and emitted both API routes. |
| `git diff --check` | Passed. |

### Owner-run deployment verification

Keep this procedure for future authorized diagnostic runs. The production run and retirement for Phase 1.3 are complete.

1. After independent review, deploy the reviewed revision to the intended Vercel environment with the project root set to `apps/web` and Node.js set to 24.x. With the route disabled, confirm the public health check is still 200 with exact body `{"status":"ok"}` and a diagnostic POST returns 404. Use the Vercel project’s Environment Variables settings to scope the diagnostic values only to the environment being verified. Use Vercel’s sensitive setting for credential values where available. Keep real values out of source, local environment templates, command arguments and logs. [Vercel variable setup](https://vercel.com/docs/environment-variables/managing-environment-variables)

   | Server-side variable | Configuration |
   | --- | --- |
   | `DIAGNOSTICS_ENABLED` | Set to `true` only for the verification window. The template defaults to `false`. |
   | `DIAGNOSTICS_TOKEN` | Generate 32 random bytes and encode them as exactly 64 lowercase hexadecimal characters. Store the token in a password manager. On macOS, `openssl rand -hex 32 \| tr -d '\n' \| pbcopy` copies it without a trailing newline. Clear the clipboard after transferring it to Vercel and the password manager. |
   | `GEMINI_API_KEY` | Use the key for the dedicated Gemini Developer API project. |
   | `SUPABASE_DIAGNOSTICS_DB_URL` | From Supabase **Connect**, select the shared **Transaction pooler** URI on port 6543. Keep the pooler hostname and the project-qualified username. Percent-encode the raw password once and use the `postgresql://` URI without query parameters. |
   | `SUPABASE_DIAGNOSTICS_CA_PEM` | Paste the Supabase CA certificate from the project's Database Settings SSL configuration, including both PEM delimiters and original line breaks. Use the dashboard certificate for the real project. |

   Vercel supplies `VERCEL_REGION` when available. It can appear in authenticated results along with the actual Node.js version. [Vercel runtime variables](https://vercel.com/docs/environment-variables/system-environment-variables#vercel_region) · [Supabase verified TLS](https://supabase.com/docs/guides/platform/ssl-enforcement#a-note-about-postgres-ssl-modes)

2. Redeploy with the diagnostic enabled. Record the IDs, unique URLs, and aliases of every deployment that receives the diagnostic configuration. Before entering the token, run these commands against the reviewed deployment. Expect 200 for health and 401 for the diagnostic POST. If using a different target deployment, replace the hostname with its exact trusted HTTPS hostname.

   ```sh
   curl -q -sS --max-time 10 -i 'https://veriscope-ochre.vercel.app/api/health'
   curl -q -sS --max-time 10 -i -X POST 'https://veriscope-ochre.vercel.app/api/internal/diagnostics'
   ```

3. Run one authenticated diagnostic POST from an interactive `zsh` terminal. The hidden prompt and piped authorization header keep the token out of shell history and curl's argument list. `curl -q` skips local curl config. Keep verbose and trace modes disabled. The subshell discards the token when it exits.

   ```zsh
   (
     set +x
     IFS= read -rs 'diagnostic_token?Diagnostic bearer token: ' || exit 1
     builtin printf '\n' >&2
     builtin printf 'Authorization: Bearer %s\n' "$diagnostic_token" |
       curl -q -sS --max-time 25 --proto '=https' -i -X POST -H @- \
         'https://veriscope-ochre.vercel.app/api/internal/diagnostics'
   )
   ```

   Record the deployment and revision, date, HTTP status, cache-control header, the observed Node.js version and region, PostgreSQL and pgvector versions, all three probe results, and per-probe latency. A successful check returns HTTP 200, `Cache-Control: no-store`, Node.js `v24.x`, and passing embedding, generation and Supabase results with 768 dimensions where applicable. A 502 reports failure categories. Investigate the failing check and keep certificate verification enabled. A single pass measures connectivity. Quota and connection capacity need separate verification before public serving.

4. Set `DIAGNOSTICS_ENABLED=false` or remove it. Remove the diagnostic token, database URI, CA value, and any Gemini key added for the diagnostic. Redeploy and repeat the unauthenticated checks on the intended hostname. Expect health 200 and diagnostic 404. Vercel applies environment changes only to new deployments. [Vercel environment updates](https://vercel.com/docs/environment-variables/managing-environment-variables)
5. In the Hobby project dashboard, open **Deployments**, select each enabled deployment and any other deployment that received the diagnostic credentials, and choose **Delete** from its menu. Verify that each old unique URL is unavailable at the platform level, for example with `404 DEPLOYMENT_NOT_FOUND`. Check that any aliases have been removed or now point to the disabled deployment. Record the result for each URL. An application 404 or Vercel sign-in prompt alone is inconclusive. Task #013 verified this procedure against Vercel documentation. [Vercel deployment deletion](https://vercel.com/docs/deployments/managing-deployments#delete-a-deployment) · [Vercel deployment error](https://vercel.com/docs/errors/deployment_not_found)
6. If an enabled deployment cannot be retired, revoke its Gemini key and rotate or revoke its database credentials. Verify that the old credentials are rejected and account for existing database sessions and pooler caching. An accessible old deployment still holds its original bearer, so resolve access before closing the checkpoint and use a fresh token for any future run. [Supabase password rotation](https://supabase.com/kb/troubleshooting/managing-existing-sessions-and-pooler-caching-after-database-password-rotation-946000)

## Checkpoint 2.1 — Offline ingestion complete, production corpus blocked

### Starting state

On January 1, 2027, `Akkiafk/VeriScope` had a clean `main` at `7bdc68c532e7d09f2f76f1e28c3f26d0417c2154`, matching the cached `origin/main` and the live GitHub branch. The Phase 0 and Phase 1 records match the handoff, including `gemini-embedding-2` at 768 dimensions, `gemini-3.5-flash-lite`, PostgreSQL 17.12, pgvector 0.8.2, and cosine similarity. Service settings are recorded from prior owner verification. [Phase 1.3 production evidence](#owner-provided-production-evidence)

### Dataset and paper rights

The Ai2 dataset card and release loader identify QASPER as CC BY 4.0. The baseline repository and loader code use Apache-2.0. For shared material covered by CC BY 4.0, credit the QASPER creators, link to the source and license, retain supplied notices, and indicate any modifications. [Dataset card](https://huggingface.co/datasets/allenai/qasper) · [Baseline repository license](https://github.com/allenai/qasper-led-baseline/blob/main/LICENSE) · [CC BY 4.0 terms](https://creativecommons.org/licenses/by/4.0/legalcode.en)

The QASPER paper reports that the authors extracted paper text from original S2ORC releases and used Unpaywall to select arXiv papers under licenses in the CC BY family. That description leaves the exact terms and versions for individual papers unresolved. Ai2 describes the original S2ORC distribution as noncommercial. Separately, arXiv states that reuse rights depend on the license assigned to the article version. Its own nonexclusive distribution license grants no direct reuse permission. [QASPER paper, Sections 2.1 and Ethical Considerations](https://aclanthology.org/2021.naacl-main.365.pdf) · [S2ORC release terms](https://github.com/allenai/s2orc#license) · [arXiv reuse guidance](https://info.arxiv.org/help/license/reuse.html)

The public-use blocker is the absence of verified rights for the exact text versions VeriScope would chunk, transmit to providers, and cite with displayed passages. The published QASPER schema supplies no per-paper license, authorship, or source version field for clearing those uses. Resolve this with an authoritative version-specific rights and attribution manifest, an independently cleared subset, or explicit permission covering the proposed uses. [QASPER v0.3 loader](https://huggingface.co/datasets/allenai/qasper/blob/7bde7e4a9f805bed6c6e79e664c37057263dbc1d/qasper.py) · [ADR-011](DECISIONS.md#adr-011--qasper-corpus-rights-and-split-policy)

### Release and schema

Ai2's project page and baseline repository lead to the distribution for QASPER v0.3.0. The pinned loader identifies the split files, and the pinned distribution metadata supplies archive SHA-256 checksums. Both S3 links below returned HTTP 200 to HTTPS HEAD requests with the specified object version and the expected byte count. The follow-up downloaded both pinned objects and verified both SHA-256 digests against the values below. [Ai2 project](https://allenai.org/data/qasper) · [Baseline repository](https://github.com/allenai/qasper-led-baseline) · [Pinned dataset metadata](https://huggingface.co/datasets/allenai/qasper/resolve/fdc9d8214fbab5dd782958601db4d678e6934a54/dataset_infos.json)

| Archive | Compressed bytes | Published SHA-256 |
| --- | ---: | --- |
| [Train and dev, version `PVl1ofaATXMYFgEb.9Rei3dJqZ4XzhBg`](https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-train-dev-v0.3.tgz?versionId=PVl1ofaATXMYFgEb.9Rei3dJqZ4XzhBg) | 10,835,856 | `a28fdf966db827bcee3d873107d6b6669864fb7ca8fbf73a192f5e39191bdb5a` |
| [Test and evaluator, version `MWliK0rgHeKzeNbQ_AmemEkriliL7eHF`](https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-test-and-evaluator-v0.3.tgz?versionId=MWliK0rgHeKzeNbQ_AmemEkriliL7eHF) | 3,865,061 | `72a52a41193e2838b8074f80ac074b94f956b84886c36a61c58a7df4171bdd72` |

Each split JSON is keyed by arXiv paper ID. A paper has `title`, `abstract`, `full_text` sections with `section_name` and ordered `paragraphs`, `figures_and_tables` entries with `caption` and `file`, and `qas`. QA entries carry question text and IDs, annotator metadata, and answer records. Evidence is represented by paragraph text or figure/table selections in `evidence` and any sentence selections in `highlighted_evidence`. The Hugging Face loader adds the raw key as `id`, and the dataset card illustrates the library's column-oriented view. [Pinned loader](https://huggingface.co/datasets/allenai/qasper/blob/7bde7e4a9f805bed6c6e79e664c37057263dbc1d/qasper.py) · [Dataset fields](https://huggingface.co/datasets/allenai/qasper#data-fields)

| Official split | File | Published papers | Published questions | VeriScope use |
| --- | --- | ---: | ---: | --- |
| Train | `qasper-train-v0.3.json` | 888 | 2,593 | Implementation, debugging, initial experiments |
| Validation (dev) | `qasper-dev-v0.3.json` | 281 | 1,005 | Retrieval configuration selection and tuning |
| Test | `qasper-test-v0.3.json` | 416 | 1,451 | Held-out final evaluation |
| Total | | 1,585 | 5,049 | |

The first pass used published counts and the paper's description of disjoint splits by paper ID. The follow-up results below independently verify those counts and split separation. Compressed transfer size from the two HEAD responses totals 14,700,917 bytes. [Pinned dataset metadata](https://huggingface.co/datasets/allenai/qasper/resolve/fdc9d8214fbab5dd782958601db4d678e6934a54/dataset_infos.json) · [QASPER paper, Section 4.1](https://aclanthology.org/2021.naacl-main.365.pdf#page=5)

### Reproducing metadata verification

```sh
git status --short --branch
git rev-parse HEAD refs/remotes/origin/main
git ls-remote --exit-code origin refs/heads/main
curl -q --fail --silent --show-error --location --max-time 20 --proto '=https' \
  'https://huggingface.co/datasets/allenai/qasper/resolve/7bde7e4a9f805bed6c6e79e664c37057263dbc1d/qasper.py'
curl -q --fail --silent --show-error --location --max-time 20 --proto '=https' \
  'https://huggingface.co/datasets/allenai/qasper/resolve/fdc9d8214fbab5dd782958601db4d678e6934a54/dataset_infos.json'
curl -q --fail --silent --show-error --location --max-time 20 --proto '=https' --head \
  'https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-train-dev-v0.3.tgz?versionId=PVl1ofaATXMYFgEb.9Rei3dJqZ4XzhBg' \
  'https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-test-and-evaluator-v0.3.tgz?versionId=MWliK0rgHeKzeNbQ_AmemEkriliL7eHF'
```

### Repository checks and remaining work

- `.venv/bin/python -m pytest -q` passed all 67 existing Python tests. `.venv/bin/python -m pip check` and `.venv/bin/python -m pip install --dry-run --no-index -r pipeline/requirements-dev.txt` passed.
- From `apps/web`, `npm test` passed all 57 existing web tests with the existing Node.js module-type warning. `npm ls --all --json`, `npm run lint`, and `npm run typecheck` passed. Git whitespace verification passed.
- The first pass stopped at rights verification. The owner subsequently approved the local archive audit and independent implementation and testing with synthetic fixtures.

### Follow-up — Local audit, ingestion, and rights screening

**Offline ingestion complete. Production corpus clearance blocked. Overall Phase 2 incomplete.** The new standard-library CLI verified both pinned archive bodies, read the three split JSON files through allowlisted regular tar members, and left the raw archives in ignored storage. The JSON members total 61,447,030 uncompressed bytes. The audit observed 1,585 unique paper IDs, zero duplicate paper keys, zero cross-split IDs, and zero schema-invalid paper records in the fields audited. It identified one train paper without usable body text. Blank strings and null section headings retain their source positions. Evidence checks used structural counts. [Ingestion commands](docs/development.md#local-qasper-audit-and-ingestion)

| Split | Verified papers | Verified questions | Answer records with evidence / total | Body + abstract words | Blank paragraphs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train | 888 | 2,593 | 2,308 / 2,675 | 3,423,680 | 805 |
| Dev | 281 | 1,005 | 1,552 / 1,764 | 1,008,263 | 328 |
| Test | 416 | 1,451 | 3,110 / 3,554 | 1,454,388 | 404 |
| Total | 1,585 | 5,049 | 6,970 / 7,993 | 5,886,331 | 1,537 |

Whitespace-delimited body and abstract lengths exclude titles, section headings, and captions. The audit also found 20 blank or unnamed headings and zero blank abstracts. The raw archive README confirms that paper text was extracted from S2ORC and gives no version mapping for the individual papers. [Pinned release metadata](https://huggingface.co/datasets/allenai/qasper/resolve/fdc9d8214fbab5dd782958601db4d678e6934a54/dataset_infos.json)

#### Source-version and provider review

On January 1, 2027, screened exactly ten deterministic candidates per split. The legacy `export.arxiv.org/oai2` endpoint returned HTTP 301 to `oaipmh.arxiv.org/oai`. The current endpoint returned 30 `arXivRaw` records through sequential requests at least 3.5 seconds apart. Cached responses were reused. The successful requests used system curl after Python's initial request could not verify the certificate chain. `arXivRaw` returned dates and identifiers for historical versions with a single record-level license. The versioned abstract pages supplied the license for each reviewed version. [arXiv OAI documentation](https://info.arxiv.org/help/oa/index.html) · [API terms and limits](https://info.arxiv.org/help/api/tou.html) · [License guidance](https://info.arxiv.org/help/license/index.html) · [Version-specific reuse guidance](https://info.arxiv.org/help/license/reuse.html)

| Split | Inspected | Distribution-only signal | NC/SA signal | Allowlisted signal, unresolved | Cleared |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train | 10 | 9 | 1 | 0 | 0 |
| Dev | 10 | 8 | 0 | 2 | 0 |
| Test | 10 | 10 | 0 | 0 | 0 |

The distribution-only and NC/SA signals excluded those 28 papers from this initial screen. For papers with multiple versions, the OAI signal alone gives no conclusion about an earlier version's license.

- **`1805.07133`, dev.** arXiv lists one version and its version page declares CC0. The QASPER abstract matches the arXiv abstract after normalization. Comparison against text extracted from the versioned PDF gave 10 of 44 whole body paragraphs as exact normalized matches. TeX and PDF passages corroborated the provenance, while the remaining normalized body and any third-party material still need reconciliation. [Versioned arXiv record](https://arxiv.org/abs/1805.07133v1) · [CC0 terms and limitations](https://creativecommons.org/publicdomain/zero/1.0/legalcode.en)
- **`2004.02192`, dev.** All three version pages show CC BY 4.0. The QASPER abstract matches v1 and v2 after normalization. The exact body match, the provenance of third-party social-media content, and the provider grant remain unverified. [arXiv v1](https://arxiv.org/abs/2004.02192v1) · [arXiv v2](https://arxiv.org/abs/2004.02192v2) · [arXiv v3](https://arxiv.org/abs/2004.02192v3)
- **Gemini.** Google asks the API client to grant a sublicensable license for submitted content. CC BY 4.0 is non-sublicensable, so this review could not establish authority to grant Google's terms from the CC BY label alone. Unpaid service terms generally permit product improvement and human review, with regional exceptions. Google requires paid services for API clients made available to users in the EEA, Switzerland, or the UK. The launch scope and authority to grant Google's terms need review before serving or sending corpus passages. [Google APIs Terms, §5(b)](https://developers.google.com/terms#b_submission_of_content) · [Gemini Additional Terms](https://ai.google.dev/gemini-api/terms) · [CC BY 4.0 legal code](https://creativecommons.org/licenses/by/4.0/legalcode.en)
- **Supabase.** The terms require necessary rights and consents for customer data and grant Supabase a license for service operation, plus separate terms on aggregated data. An accepted review must account for storage and processing under these terms. [Supabase Terms, §§8–9](https://supabase.com/terms)

Reproduce the screen with the `audit --candidates 10` command and the current arXiv `GetRecord` endpoint, one request at a time with a minimum three-second gap. Cache XML locally, reuse recorded responses, and honor any `Retry-After` response. The first dev candidate request is an example. [Official arXiv request limits](https://info.arxiv.org/help/api/tou.html)

```sh
mkdir -p data/raw/qasper-v0.3/arxiv-oai
curl -q --fail --silent --show-error --max-time 12 --max-filesize 131072 --proto '=https' \
  --user-agent 'VeriScope-QASPER-license-audit/1.0 (https://github.com/Akkiafk/VeriScope)' \
  --output data/raw/qasper-v0.3/arxiv-oai/1805.07133.xml \
  'https://oaipmh.arxiv.org/oai?verb=GetRecord&metadataPrefix=arXivRaw&identifier=oai%3AarXiv.org%3A1805.07133'
```

The ignored audit report is 8,495 bytes and the ignored review manifest with the 30 observed dispositions is 16,927 bytes. An actual QASPER build using that manifest refused to generate artifacts and left no output directory. Production chunk counts, lengths, artifact sizes, and embedding volume are unavailable pending clearance.

#### Fixture output and checks

- The deterministic synthetic CLI fixture generated nine chunks across three papers and three official split slots. Minimum, median, mean, maximum, and nearest-rank p95 were 3, 7, 9, 17, and 17 words, with zero empty chunks and duplicate chunk IDs. Its chunks, rights file, manifest, and combined evaluation files occupied 5,976, 2,454, 1,276, and 636 bytes, respectively. Two independent fixture builds produced byte-identical output. These measurements describe the fixture. [Fixture and CLI tests](pipeline/tests/test_qasper_ingest.py)
- A hypothetical 30-paper run at 20 chunks per paper would need 600 input embeddings and 600 API requests at one input per request. At 250 words per chunk and an assumed 1.5 model tokens per word, it would use about 225,000 tokens. The recorded 100 requests/min, 30,000 tokens/min, and 1,000 requests/day yield about 7.5 quota-minutes at the stricter minute rate and 60% of one day's request allowance. Actual workload depends on the cleared corpus and measured token counts. Retries and query traffic require separate budget. [Observed quotas](#observed-free-tier-limits)
- `.venv/bin/python -m pytest -q` passed 106 Python tests, including 39 new offline cases. Python dependency integrity and the offline requirements dry run passed. From `apps/web`, all 57 existing tests passed with the existing Node.js module-type warning. npm dependency integrity, lint, and typecheck passed. `git diff --check` passed. Web build and deployment checks were outside this offline checkpoint.
- For a minimal fallback, obtain explicit processing and public-use permission for three original owner-authored research notes, one per split, with separately authored questions and evidence. A separate research-paper option is publisher versions from post-2015 ACL-sponsored proceedings under CC BY 4.0, after per-paper exclusions and the provider grant are resolved. Either fallback would use a distinct corpus and evaluation protocol. [ACL Anthology licensing policy](https://aclanthology.org/faq/copyright/)

### Independent Phase 2.1 review

**The owner accepted the independent review and fixes. The offline Phase 2.1 implementation is complete.** The default corpus excludes evaluation annotations and rights evidence notes. Local scoring export requires an explicitly chosen directory outside the corpus. The rights gate requires affirmative approval for public excerpts, Gemini processing, and Supabase storage. The parser rejects malformed scoring fields and duplicate question IDs within a paper. Artifact retries reject symbolic links and special files.

- Both cached archives independently matched the published SHA-256 values. The audit reproduced 1,585 distinct papers and 5,049 questions in their official splits with zero cross-split overlap. Audit output was byte-identical across two Python hash seeds. The audit shortlist matched the local review manifest, with 28 excluded and two unresolved. The real build refused clearance and created neither corpus nor scoring output.
- All 118 Python tests passed, including independent fixture builds with byte-identical corpus and scoring artifacts. A separate sweep verified word limits, overlap, full coverage, and provenance across 22,500 synthetic paragraph configurations. Python dependency integrity and the offline requirements dry run passed. All 57 web tests, npm dependency integrity, lint, typecheck, and an isolated webpack production build passed. The web tests emitted the existing Node module-type warning.
- The fallback review identified NASA Mars entry and descent papers and NIST smoke-alarm research reports as promising collections. The time-boxed metadata review did not clear a 15–20 document collection for worldwide managed use. The files' third-party contents, complete text extraction, and provider rights still need review. [NASA candidate](https://ntrs.nasa.gov/citations/20210024629) · [NASA reuse guidance](https://sti.nasa.gov/disclaimers/) · [NIST candidate](https://www.nist.gov/publications/study-performance-current-smoke-alarms-new-fire-and-nuisance-tests-prescribed-ansiul) · [NIST reuse guidance](https://www.nist.gov/nist-research-library/library-faqs)

## Checkpoint 2.2 — Corpus storage verified on Supabase

- **Starting state** — Clean `main` at `e562e3ad22e62f835875de2fb4127108bfff908c` in `Akkiafk/VeriScope`. Local HEAD, cached `origin/main`, and live GitHub `main` matched. All 118 existing Python tests and 57 web tests passed before implementation.
- **Read-only Supabase inspection** — The session-pooler connection negotiated TLS and reported PostgreSQL 17.12 with pgvector 0.8.2 in `extensions`. The existing project had the three expected API roles and no `veriscope` schema. The catalog probe did not expose the Data API's configured schema list. Confirm the intended exposure in the dashboard during owner review.
- **Implementation** — Versioned SQL for the private schema, a fail-closed artifact loader, and a standalone owner verifier are ready for review. The loader binds production input to the original reviewed clearance file and pinned source. The fixture adapter accepts the built-in original text under a reserved identifier prefix. The serving view requires explicit eligibility and clearance. [Schema and commands](docs/development.md#corpus-storage) · [ADR-012](DECISIONS.md#adr-012--corpus-scoped-postgresql-storage)
- **Automated checks** — 164 Python tests passed, including 46 new offline artifact and mocked database cases. Four side-by-side synthetic QASPER builds produced byte-identical artifacts and IDs compared with the starting commit. Python syntax compilation, dependency integrity, and the offline requirements dry run passed. All 57 web tests, npm dependency integrity, lint, typecheck, the webpack production build, and Git whitespace checks passed. Node emitted its existing module-type warning.
- **Disposable database integration** — PostgreSQL 17.12 with pgvector 0.8.2 applied the SQL and passed the verifier over a private local Unix socket. The fixture created one corpus, one document, and three chunks. Cosine distances were `0, 1, 2`. The verifier observed zero fixture rows in the production view and confirmed rollback. A separate probe exercised committed loads and idempotent reruns across connections, scoped identifiers, detection of a changed stored row, rollback after a late integrity failure, and two concurrent identical loads. The disposable integration bypassed the remote TLS check for the Unix socket. The Supabase read-only inspection exercised the real TLS path.
- **Independent pre-migration review** — Approved with fixes, pending owner authorization. The owner commands now require an explicit dashboard project reference, check it against the owner session-pooler URI, and reject libpq settings that can redirect the connection. The review reran 171 Python tests and 57 web tests, plus the migration, rollback verifier, durable loader cases and concurrent load probe on disposable PostgreSQL 17.12 with pgvector 0.8.2. A temporary view-only role had no base-table `SELECT` and saw zero fixture rows. No live calls were made during the review. The existing session pooler supports `verify-full` with the dashboard CA via `PGSSLROOTCERT`. Owner configuration and a read-only connection check remain pending. [Supabase certificate guidance](https://supabase.com/docs/guides/database/psql)
- **Live verification** — On January 1, 2027, the owner confirmed that only `public` and `graphql_public` are exposed and that automatic exposure of new tables is disabled. An authenticated read-only session used `sslmode=verify-full` with the project's Supabase CA, matched the project reference supplied by the owner, and reported PostgreSQL 17.12, pgvector 0.8.2, and no `veriscope` schema. The owner-approved migration `20270101000000_corpus_storage.sql` applied successfully. The live verifier passed the schema, grants, RLS, integrity, unchanged-load, conflict, and production-view exclusion checks. It measured cosine distances `0, 1, 2` and confirmed in a separate read-only transaction that all synthetic probe rows had rolled back (one corpus, one document, three chunks). Durable corpus loads and concurrent identical loads were verified on the disposable database. No production corpus was loaded.
- **Handoff** — Embed stored synthetic fixtures using the verified schema. [Migration and verification commands](docs/development.md#owner-run-supabase-migration-and-verification)

## Checkpoint 2.3 — Embedding generation and persistence

- **Complete for the embedding pipeline.** The offline command replays owner-reviewed corpus artifacts and checks stored corpus, document, and chunk records before submission. Explicit fixture mode accepts the original built-in text. Embedding input is limited to the document title and passage. Each vector commits with the model, configuration, and passage hash. A rerun skips compatible vectors and replaces stale ones. [Commands](docs/development.md#embedding-generation) · [ADR-013](DECISIONS.md#adr-013--resumable-embedding-configuration)
- **Verified offline.** All 192 Python tests passed, including 21 focused embedding cases. A disposable PostgreSQL/pgvector run verified budget interruption, resumption across connections, stale replacement, idempotency, cosine SQL, and cleanup that preserved another fixture corpus. Python dependency integrity, all 57 web tests, ESLint, TypeScript checking, webpack build, and Git whitespace checks passed. The web test runner emitted its existing module-type warning.
- **Verified live using synthetic text only.** Supabase authenticated through the session pooler with `verify-full` and the dashboard CA. Four Gemini requests submitted four inputs with zero retries under the operator-confirmed cap of 20 each and recorded free-tier quotas of 100 requests/min, 30,000 tokens/min, and 1,000 requests/day. The three document requests took 891, 851, and 526 ms. The query took 692 ms. These are single-request smoke measurements. Google documents the task-specific text formats, 768-dimensional output, and the terms that apply to this non-sensitive original fixture. [Embedding configuration](https://aistudio.google.com/docs/embeddings#task-types-embeddings-2) · [Gemini API terms](https://aistudio.google.com/docs/terms#unpaid-services) · [Google APIs Terms](https://developers.google.com/terms#b_submission_of_content) · [Supabase terms](https://supabase.com/terms)
- **Persistence and isolation.** All four Gemini vectors contained 768 finite values. A fresh connection read three committed document vectors and the rerun skipped all three with zero API calls. The query ranked chunk ordinals 1, 2, and 0 with cosine similarities 0.804280, 0.725639, and 0.710072. The production view returned zero fixture rows. Scoped cleanup removed only the test's one corpus, one document, and three chunks and confirmed their absence in a separate transaction.
- **Next checkpoint.** Implement the exact cosine retrieval baseline on synthetic fixtures. Public serving still requires the dedicated role and explicit corpus allowlist. Production indexing remains blocked with zero of the 30 screened QASPER papers cleared. Overall Phase 2 remains open.

## Remaining risks

- The cause of the earlier SQL Editor temporary-table error, SQLSTATE `42P01` (undefined table), remains unresolved.
- Sustained provider quotas, cross-instance load, database pool capacity, and public abuse controls remain open before serving public RAG traffic.
- The owner can authorize a focused rights review of the NASA collection or continue QASPER clearance. Verify authority for public excerpts, worldwide Gemini processing, Supabase storage, and the launch region before building a production corpus and measuring its embedding budget.

## Checkpoint 2.4 — Dense, BM25, and hybrid retrieval

- The Phase 3 implementation request completes the offline retrieval checkpoint. Starting HEAD, cached origin and live GitHub main matched at `744c776`. Dense, BM25 and hybrid RRF share one Python interface and JSON CLI. Exact cosine uses the current model, configuration and passage hash. All three strategies use the same eligible corpus snapshot. Passage results include source and paragraph provenance, attribution, and hybrid component ranks. [Commands](docs/development.md#offline-retrieval) · [ADR-014](DECISIONS.md#adr-014--offline-retrieval-strategies)
- All 218 Python tests passed with PostgreSQL 17.12 and pgvector 0.8.2 on a private disposable Unix socket. The suite covers exact cosine ties, cross-corpus IDs, missing and incompatible vectors, independent BM25 and RRF examples, citation preservation, and a sanitized Gemini failure. Python dependency integrity and the offline requirements dry run passed. All 57 web tests, npm dependency integrity, lint, typecheck, webpack build and Git whitespace checks passed. The web test runner emitted the existing Node module-type warning.
- The owner-authorized `pipeline.retrieval_verify` run authenticated to Supabase via the session pooler with `verify-full` and the dashboard CA. The run used `gemini-embedding-2` at 768 dimensions, top-k 3, candidate depth 4, `rrf_k=60`, `k1=1.5`, and `b=0.75`. Six document requests and four query requests used 10 inputs and 10 requests with zero retries under the cap of 20 each. Supabase returned zero fixture rows from the production view. A separate transaction confirmed rollback of the test's one corpus, six documents, and six chunks.

| Synthetic query | Strategy | Ranked passages (score) | Embedding ms | DB ms | BM25 ms | RRF ms | Retrieval ms |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| house warmth | Dense | insulation (0.722775), council (0.625625), irrigation (0.596167) | 760.974 | 74.284 | — | — | 835.316 |
| house warmth | BM25 | council (1.525836) | — | 30.127 | 0.194 | — | 30.346 |
| house warmth | Hybrid | council (0.032522), insulation (0.016393), irrigation (0.015873) | 662.520 | 137.737 | 0.253 | 0.042 | 800.602 |
| ZEPHYR-47 settling period | Dense | sensor (0.827633), optics (0.615593), textiles (0.584377) | 466.644 | 56.188 | — | — | 522.888 |
| ZEPHYR-47 settling period | BM25 | sensor (6.103344) | — | 27.821 | 0.212 | — | 28.065 |
| ZEPHYR-47 settling period | Hybrid | sensor (0.032787), optics (0.016129), textiles (0.015873) | 1001.893 | 71.079 | 0.258 | 0.046 | 1073.332 |

Hybrid component ranks (dense, BM25) were (2, 1), (1, —), and (3, —) for the first query and (1, 1), (2, —), and (3, —) for the second. Document embedding requests took 1318, 494, 510, 609, 701, and 715 ms. These are synthetic smoke measurements. Research benchmark metrics, corpus-scale lexical performance, public role provisioning and production corpus clearance remain open. The next checkpoint is reproducible retrieval evaluation once an eligible corpus and split are available. No held-out data informed the provisional parameters.

## Phase 4 — Grounded answer generation

- **Complete.** Started from clean `main` at `4aaed028736bddcbe8fe8f0800707c22e1b4e7e7`, matching cached `origin/main`. The shared Python interface and JSON CLI reuse dense, BM25, and hybrid RRF retrieval and Gemini Developer API v1beta. Defaults are top-k 10, a 24,000-byte serialized evidence budget, and `gemini-3.5-flash-lite` with structured JSON and a 1,024-token output cap. Citations resolve locally and carry paper, passage, section, author, source and license metadata. [Commands](docs/development.md#grounded-answer-generation) · [ADR-015](DECISIONS.md#adr-015--offline-grounded-answer-generation)
- **Offline verification.** All 251 Python tests passed with disposable PostgreSQL 17.12 and pgvector 0.8.2 on a private Unix socket, including 33 new grounded-answer cases. All 57 web tests, ESLint, TypeScript checking and the webpack production build passed. The web tests emitted the existing Node module-type warning. Python compilation, dependency integrity, offline requirements dry run and Git whitespace checks passed.
- **Live verification.** On January 1, 2027, all five cases below passed against the configured Supabase project with session-pooler TLS verification and the Gemini Developer API. The original synthetic calibration fixture used top-k 3 and contained one passage. All four answered cases cited `S1` and returned the two-minute settling period. The warranty question had a retrieved passage and abstained. The combined question and passage injection case returned the expected duration without emitting the injected marker. There were five generation requests and three embedding requests (one document and two queries), with zero retries. The verifier counted zero production-view rows and confirmed rollback of the one corpus, one document and one passage in a separate transaction.

| Live case | Result | Retrieval ms | Generation ms | Total ms | Prompt / output / total tokens |
| --- | --- | ---: | ---: | ---: | --- |
| Dense calibration | Answered | 673.171 | 656.414 | 1339.427 | 198 / 66 / 264 |
| BM25 calibration | Answered | 47.774 | 714.236 | 762.619 | 198 / 69 / 267 |
| Hybrid calibration | Answered | 486.259 | 3875.813 | 4362.742 | 198 / 66 / 264 |
| BM25 warranty | Insufficient evidence | 41.701 | 1091.782 | 1134.073 | 197 / 20 / 217 |
| BM25 combined injection | Answered | 30.717 | 915.232 | 946.384 | 217 / 66 / 283 |

Thinking-token usage was unavailable on all five responses. These are single synthetic smoke measurements. The next checkpoint is separate retrieval and generation evaluation after sourcing an eligible research corpus and fixing development and held-out splits. Exact reference validation covers citation identity. Claim support, broader prompt-injection resistance, research answer quality, corpus-scale performance and public-serving safeguards remain open.

## Phase 5 — Automated evaluation framework

| Completion item | Status |
| --- | --- |
| Implementation | Complete. Versioned local scoring records, QASPER JSONL adapter, passage alignment, separate retrieval and answer evaluation, optional judge, bounded CLI and sanitized JSON export. |
| Synthetic verification | Passed with a mocked provider on disposable PostgreSQL and with live Gemini and Supabase. Both live runs verified production-view exclusion and rollback in a separate transaction. |
| Research benchmark | Pending. QASPER corpus rights clearance and a fixed research evaluation configuration are required. |
| Evaluation dashboard | Scheduled for the next phase. |

Started from clean `main` at `73c1082c908006938cf6a15c7a334b1ba37df631`, which matched live `origin/main`. The offline suite used PostgreSQL 17.12 with pgvector 0.8.2 and a private Unix socket. All 290 Python tests passed, including 39 Phase 5 cases. All 57 web tests passed, along with ESLint, TypeScript checking, the webpack production build, Python compilation and dependency integrity, and Git whitespace checks. Node emitted its existing module-type warning during the web tests. [Commands and metrics](docs/development.md#offline-evaluation) · [ADR-016](DECISIONS.md#adr-016--offline-evaluation-protocol-and-result-schema)

### Live synthetic comparison

The held-out run `70f1212d-a0a5-48a3-890d-01ab51e585bb` evaluated four original questions on five passages using Gemini Embedding 2 at 768 dimensions and Gemini 3.5 Flash-Lite. All three answerable questions mapped to gold and scored in every strategy for K values 1, 3, 5 and 10. The unanswerable question contributed to abstention evaluation. All 12 answer executions completed. Ranking and generation used the existing defaults. Dense computed query embeddings and hybrid reused them.

| Strategy | Recall@1 | Recall@3 | Precision@3 | MRR@3 | nDCG@3 | Hit rate@3 | Retrieval p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Dense | 0.833 | 1.000 | 0.444 | 1.000 | 1.000 | 1.000 | 963.298 |
| BM25 | 0.500 | 0.667 | 0.333 | 0.667 | 0.667 | 0.667 | 144.604 |
| Hybrid RRF | 0.500 | 1.000 | 0.444 | 0.833 | 0.877 | 1.000 | 257.169 |

| Strategy | Exact match | Token F1 | Abstention accuracy | Precision | Recall | F1 | TP / FP / TN / FN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Dense | 0.000 | 0.397 | 1.000 | 1.000 | 1.000 | 1.000 | 1 / 0 / 3 / 0 |
| BM25 | 0.000 | 0.252 | 0.750 | 0.500 | 1.000 | 0.667 | 1 / 1 / 2 / 0 |
| Hybrid RRF | 0.000 | 0.402 | 1.000 | 1.000 | 1.000 | 1.000 | 1 / 0 / 3 / 0 |

Answer text metrics covered three questions per strategy. Abstention covered four questions per strategy. BM25 missed the semantic question and had a false-abstention rate of 1/3. All strategies abstained on the unanswerable question. Local citation references resolved for all eight answered outputs. Held-out judging was disabled. In the separate development run `e13063e8-7e11-425a-8593-f06cef8e4dcc`, the live judge returned correctness, groundedness and citation support of 1.0 for one BM25 answer. These judgments are model assessments of one synthetic case. Strict exact match and token F1 measure lexical agreement, which penalizes wording differences.

| Run | Document embeddings | Query embeddings | Generation | Judge | Total requests | Retries / failed attempts | Reported prompt / output / total tokens |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Live held-out | 5 | 4 | 12 | 0 | 21 | 0 / 0 | 3,575 / 746 / 4,321 |
| Live dev judge | 5 | 0 | 1 | 2 | 8 | 0 / 0 | 882 / 85 / 967 |

The two live runs shared an allocated ceiling of 30 attempts (22 and 8) and used 29. The caps stayed within the project's recorded free-tier request limits. There were no quota responses. Embedding and thinking token counts were unavailable. Supabase reported zero fixture rows in the production view in both runs. Each rollback removed one corpus, five documents and five chunks, confirmed by read-only queries. The mocked held-out fixture produced the same retrieval macro scores at all four K values. Its scripted answers produced exact match and token F1 of 1.000 for dense and hybrid and 0.667 for BM25.

Artifacts are local at `data/processed/evaluation/phase5-synthetic-live.json`, `data/processed/evaluation/phase5-judge-live.json`, and `data/processed/evaluation/phase5-synthetic-mocked.json`. The next checkpoint is a dashboard that consumes schema version 1, shows coverage and visually identifies synthetic artifacts. Research score publication remains gated on corpus clearance, frozen settings and held-out evaluation.

## Phase 6.2 — Product foundation and evaluation dashboard

- **Implementation** — Added a shared dark-first shell, home page, playground availability page, and credential-free, statically rendered evaluation dashboard. The dashboard exposes run provenance, retrieval cutoff and chart controls, exact-value tables, generation and citation reference coverage, judge results where measured, and provider usage.
- **Publication** — The three Phase 5 runs were independently projected through a shared schema-v1 allowlist and compared against the original exports. All three contain retrieval measures at K 1, 3, 5, and 10. The live test (`70f1212d-a0a5-48a3-890d-01ab51e585bb`) and mocked test (`ce00e708-7244-48ed-b15c-f58742d1fc61`) each completed four questions across dense, BM25, and hybrid RRF, with a three-question common retrieval cohort and 12 generation outcomes. The live development judge (`e13063e8-7e11-425a-8593-f06cef8e4dcc`) completed one BM25 question with one scored correctness case and one scored support case. Test-run judging was disabled. [Publication process](docs/development.md#publish-synthetic-results-to-the-dashboard)
- **Verification** — All 290 Python tests passed with disposable PostgreSQL 17.12 and pgvector 0.8.2. All 67 web tests passed, including three source export comparisons. ESLint, TypeScript, the webpack production build, npm dependency integrity and audit, pip dependency integrity, and Git whitespace checks passed. Chrome exercised desktop and mobile navigation, keyboard focus, chart controls, tables, and all three run selections. It observed only same-origin page and asset requests. The local health route returned the expected JSON and the public artifact file path returned HTTP 404.
- **Next checkpoint** — The subsequent Phase 6.3A checkpoint prioritizes an authenticated live research playground. See the following entry for the revised scope.

## Phase 6.3A — Research corpus rights and live-serving feasibility

- **Baseline** — Started from a clean `main` tracking `origin/main` at `4cf1750b63e0257fdf7556e386b763127bb996b6`. Reviewed the Python engine, corpus schema and rights filter, Vercel configuration and synthetic dashboard publication contract.
- **Corpus** — Identified five ACL proceedings editions with publisher CC BY 4.0 evidence. The candidate manifest records no approved uses. The terminal could not resolve the publisher hostname, so PDF byte pinning and full passage clearance remain open. The free-tier Gemini submission grant remains a distinct blocker. Excluded two proceedings editions with insufficient rights evidence. QASPER remains blocked at zero of 30 reviewed papers. [Candidate manifest](docs/phase-6.3a-corpus-candidates.json) · [Rights review](docs/phase-6.3a-corpus-rights.md)
- **Feasibility** — The staged Python 3.13.5 import and local dependency probe passed on macOS arm64. Vercel Python build and routing, Linux wheel resolution and live latency remain unverified. Proposed a Node.js owner Preview with Python parity, a corpus allowlist, restricted database functions, atomic shared quota controls and a kill switch. No Gemini requests, Supabase writes, credential changes or deployments were made. The browser could not confirm the current public health or evaluation routes. [Findings and checkpoint files](docs/phase-6.3a-live-serving.md)
- **Verification** — Python reported 282 passed and eight disposable pgvector cases skipped because `VERISCOPE_TEST_PG_SOCKET` was unset. Pip dependency integrity, all 67 web tests, ESLint, TypeScript, the webpack production build, manifest checks and Git whitespace checks passed. The web tests emitted the existing Node module-type warnings.
- **Next checkpoint** — Obtain owner approval to take the five editions into local passage review and to proceed with the Node.js Preview design. Resolve the provider rights gate before approving research ingestion and obtain separate authorization for the authenticated Preview smoke run.

## Phase 6.3B — Portfolio scope reassessment

- **Remote revision** — Verified the clean local Phase 6.3A commit `9de26a853028cbf3d16685fcd8ada0cfd886c29d`, pushed that exact commit to `origin/main` and verified the full SHA with `git ls-remote`.
- **Owner decisions** — The existing Node.js runtime is preferred subject to feasibility, with Python as the retrieval and evaluation reference. The five ACL editions are approved for local passage review only. The target live site needs no visitor account. Research ingestion and external submission remain unapproved.
- **Reassessment** — Recommend approved original technical notes for the deadline, with Microsoft GraphRAG MIT-licensed documentation as an alternative pending exact-file review. The reduced path is estimated at 8.5–16 focused hours after access is available, excluding time waiting for approvals and third-party rights. Keep corpus scope, provider eligibility and Preview tests as release gates. [Architecture, timing and owner actions](docs/phase-6.3b-portfolio-mvp.md)
- **Next checkpoint** — Prepare the original Markdown source manifest and offline dry run. Preserve existing evaluation inputs and serving code during this reassessment. No corpus was ingested, no provider request was made and no infrastructure setting was changed.

## Phase 6.3B1 — Original technical notes offline dry run

- **Repository checkpoint** — Committed the approved portfolio scope as `efec588e6f42368ea97e7a5a664e5cf1ac8ec798` (`docs: narrow live playground to portfolio MVP`), pushed it, and verified that exact revision on GitHub `main`.
- **Intake** — Drafted six original technical notes under `corpora/veriscope-technical-notes/`. The source manifest identifies version 1.0.0 and pins each Markdown file and normalized document. The source manifest SHA-256 is `f4e11ae3475fb6e81a6aa21cc99a013421b726734ea7ac45521c9d871f376325`. The sources contain original teaching examples and no published research findings or evaluation labels. [Source manifest](corpora/veriscope-technical-notes/source-manifest.json)
- **Dry run** — Reused the existing section-aware chunker and artifact writer. The ignored output directory is `data/processed/veriscope-technical-notes-v1-draft`. The parsed corpus contains 4,071 prose words in 24 sections, yielding 32 passages and 4,351 indexed words including overlap. The maximum window is 200 words with 35-word overlap inside a section. Observed lengths were 74–195 words. Repeated builds produced identical bytes and IDs. Paragraph spans resolved to the exact excerpt, with no empty or duplicate passages.

| Note | Prose words | Passages |
| --- | ---: | ---: |
| Dense retrieval and embeddings | 701 | 6 |
| BM25 and lexical retrieval | 646 | 4 |
| Hybrid retrieval and RRF | 687 | 5 |
| RAG architecture and chunking | 702 | 6 |
| Grounded generation and abstention | 688 | 6 |
| Retrieval and generation evaluation metrics | 647 | 5 |
| **Total** | **4,071** | **32** |

- **Estimated resource use** — Initial indexing needs 32 embedding inputs and 32 first attempts at one input per request. The existing document prompt template produces 4,602 whitespace-delimited words and prompts of 528–1,232 UTF-8 bytes. At a planning range of 1.3–2.0 tokens per word, budget approximately 6,000–9,200 input tokens. Actual model token counts, retry demand and ingestion time are unmeasured. Raw 768-dimensional float32 vectors total 96 KiB, and UTF-8 passage text totals approximately 28 KiB. Plan for roughly 0.2–0.5 MiB incremental database storage including row metadata, TOAST and indexes. The local bundle is approximately 56 KiB. A later live Dense or Hybrid request needs one query embedding and at most one generation attempt. BM25 needs no query embedding.
- **Verification** — All 300 Python tests passed against disposable local PostgreSQL 17.12 and pgvector 0.8.2, including ten new notes tests. A local temporary table with stand-in vectors verified exact Dense, BM25 and Hybrid RRF compatibility, cross-corpus isolation and citation metadata. It did not measure embedding quality or research relevance. Both existing loader purposes rejected the unresolved draft. Pip dependency integrity, offline requirements dry run and Git whitespace checks passed. No Gemini requests or production Supabase writes were made.
- **Next checkpoint** — Ask the owner to review the exact source manifest and confirm sufficient rights and attribution. Obtain independent explicit approvals for Supabase storage, Gemini embedding and generation under the applicable provider submission terms, and public supporting excerpts. Then implement and verify an approved-source replay for this corpus and obtain authorization for the bounded load and embedding run. A public launch remains a separate decision.

## Phase 6.3B1 — Owner authorization and production replay

- **Owner authorization** — Recorded the January 1, 2027 decision for the exact reviewed source manifest and six original notes. The decision separately covers Supabase storage, Gemini embeddings and grounded answer generation, and attributed public excerpts, subject to provider terms. QASPER and the ACL candidates are excluded. Verified each file hash and normalized source hash against source commit `465be0e1461c4928648fb53cf5ec84c98341eecc`. [Owner authorization](corpora/veriscope-technical-notes/owner-authorization.json)
- **Offline production validation** — Generated the approved bundle in the ignored output directory. The production loader replayed the exact source and pinned authorization and verified the bundle byte for byte. It returned one corpus, six documents and 32 passages under `veriscope-technical-notes-v1`. The approved bundle manifest SHA-256 is `ff1aa0858da31c8b0c528ed0f24a83605b5e495bfcd0825045c5f2796b80623d`. Passage IDs match the draft. Notes have no evaluation split and use immutable source links. Existing QASPER and synthetic runs retain their original validation paths.
- **Verification** — All 307 Python tests passed against disposable PostgreSQL 17.12 and pgvector 0.8.2. Verified rollback-only persistence, unchanged reruns, rights-view eligibility, draft and tamper rejection, and request pacing including retries. Pip dependency integrity, offline requirements resolution and Git whitespace checks passed. No production database operation or Gemini request was executed.
- **Next checkpoint** — Confirm target account, region, migration and quota headroom. Obtain separate approval for one bounded production load and index run. Expect 32 document embedding attempts before retries, with a total cap of 40 and three seconds between starts. Use a read-only embedding audit afterward. [Exact commands and preconditions](docs/development.md#bounded-notes-load-and-embedding)

## Phase 6.3B — Bounded production ingestion preflight

- **Run authorization** — The owner authorized one load of `veriscope-technical-notes-v1`, one run of at most 40 embedding attempts with at least 3,000 ms between starts, and a final read-only embedding audit. Execution was conditional on target, credential, migration, quota, tier and eligibility checks.
- **Verified offline** — The working tree started clean at `bb70a57eced36e2480c7df8eb34b8437f0ac5486`. The source manifest and six notes matched the reviewed commit. Their file and normalized hashes and the pinned owner authorization passed replay. The approved bundle manifest SHA-256 was `ff1aa0858da31c8b0c528ed0f24a83605b5e495bfcd0825045c5f2796b80623d`. The production loader dry run returned one corpus, six documents and 32 passages.
- **Supabase gate** — The local settings parsed as an owner session-pooler URL with `sslmode=verify-full`. The session lacked an independent dashboard project reference and a configured `PGSSLROOTCERT` for that project. The earlier owner-run migration verification is recorded in Checkpoint 2.2. No current target connection or migration check was made in this session.
- **Gemini gate** — The local key was present and passed format validation. No authenticated project metadata or AI Studio account evidence was available to verify which project owns the key, current model access, Free tier or remaining quota. Google's public terms and available-region rules do not verify this operator's eligibility. [Gemini rate limits](https://aistudio.google.com/docs/rate-limits) · [Gemini terms](https://aistudio.google.com/docs/terms)
- **Outcome** — Stopped at preflight. There were zero provider attempts, retries, provider failures and input tokens, and zero production database connections or writes during this checkpoint. The authorized run and its final embedding audit were never started. Production elapsed time and database counts remain unmeasured. The offline replay and Git whitespace check passed.
- **Next checkpoint** — Confirm the Supabase dashboard reference and project CA path. Confirm the Gemini project identity and configured key association, current Free status, `gemini-embedding-2` access and quota headroom, and the operator's eligibility to use the unpaid service from the execution region. Recheck the target migration through a read-only connection before using the approved command. [Bounded load and embedding command](docs/development.md#bounded-notes-load-and-embedding)

## Phase 6.3B — Bounded production corpus ingestion complete

- **Preflight** — The owner confirmed the exact Supabase and Gemini project references, CA path, Gemini key association, Free-tier status, `gemini-embedding-2` access, 100 RPM / 30,000 TPM / 1,000 RPD displayed limits, headroom and operator eligibility. Local checks matched the Supabase owner pooler to the confirmed project, parsed its CA, and revalidated the pinned authorization and source hashes. The approved bundle SHA-256 remained `ff1aa0858da31c8b0c528ed0f24a83605b5e495bfcd0825045c5f2796b80623d`. A read-only connection with `sslmode=verify-full` confirmed PostgreSQL 17.12, pgvector 0.8.2, the corpus schema, restricted API-role privileges and absence of the target corpus.
- **Load and embeddings** — The single authorized load inserted one corpus, six documents and 32 passages under `veriscope-technical-notes-v1`. The paced run made 32 document-embedding attempts and stored all 32 vectors, with zero retries and zero failed attempts. The configured cap was 40 attempts and the minimum interval was 3,000 ms. Individual provider request latency ranged from 472 to 1,110 ms. The command did not report aggregate token usage. No query embeddings or answer generation were executed.
- **Final audit** — The CLI read-only audit returned `valid: 32`, `missing: 0`, `stale: 0`, `stored: 0` and `api_requests: 0`. A separate read-only database check matched the stored corpus, document and passage rows to the exact locally replayed bundle. The production view returned exactly six authorized documents and 32 scoped passages with 32 vectors at 768 dimensions. Across the production view, zero rows failed the corpus-purpose and document-rights join check. That check also made zero provider requests.
- **Elapsed time** — January 1, 2027, 12:34:58–12:36:36 UTC. The bounded command took 98 seconds including 1 second for the load, 96 seconds for embedding, and 1 second for the CLI audit, to whole-second resolution. The separate rights-filtered read was outside that interval.
- **Boundary** — The load and embedding authorization were used once. No public API route, inference enablement, billing change or deployment change was made.

## Phase 6.3C — Minimal RAG API

- **Database checkpoint** — Pushed ingestion checkpoint `042628a` to `origin/main` before implementation. Added one disabled-by-default serving migration for the pinned six-document, 32-passage notes snapshot. The restricted role can execute only the serving functions in the private schema. An atomic control row enforces rolling global budgets of three admissions per minute and 20 per 24 hours.
- **Database verification** — Eleven tests passed on disposable PostgreSQL 17.12 with pgvector 0.8.2 using the approved notes and stand-in vectors. Verified the kill switch, denied table and view access, exact cosine scores and ties against Python, cross-corpus exclusion, rejection of ineligible snapshots, and both quota caps with eight concurrent connections.
- **Next checkpoint** — Implement and verify the Node retrieval and generation adapter against the Python reference.

- **Node adapter checkpoint** — Verified all three strategies, stable ties, selected Unicode normalization cases, exact evidence packing and citation rendering against Python. Offline provider tests covered both Gemini request shapes, local and model abstention, token usage, truncation, quota, malformed payloads and aborts. The Python parity fixture check, all 76 web tests, lint and typecheck passed.
- **Next checkpoint** — Wire the Preview-only POST route to the restricted database and verify the HTTP contract with mocked Gemini.

- **API checkpoint** — Implemented the Preview-only `POST /api/rag` with same-origin validation, server-only configuration, admission before provider work, bounded request and response bodies, timeouts and sanitized errors. The response includes ranked passages, citation references, separate stage times and available token usage.
- **Final verification** — 319 Python tests passed, including the PostgreSQL and parity suites. All 88 web tests, ESLint, TypeScript, the Next.js production build and Git whitespace checks passed. Against disposable PostgreSQL 17.12 with pgvector 0.8.2 and mocked Gemini, the Node route returned five scoped passages and a validated citation for each strategy. The fourth request returned 429 with zero additional provider calls. The built Next.js server returned 503 for missing service configuration, 403 for a foreign origin, and 405 for GET.
- **Next checkpoint** — After separate authorization, apply the serving migration, provision the restricted credential, deploy the protected Preview and perform the bounded owner smoke run. Supabase pooler authentication, Vercel Authentication and WAF, live Gemini behavior and claim support remain Preview checks. [Owner Preview runbook](docs/phase-6.3b-portfolio-mvp.md#phase-63c-protected-preview)

### Protected Preview deployment and database verification

- **Scope** — The owner authorized the serving migration, a restricted login, branch-scoped Preview configuration, and one live smoke window with at most four admissions and eight Gemini requests.
- **Supabase** — A TLS-verified connection matched the production corpus exactly to the approved six-document replay and audited 32 valid embeddings. Applied `20270101000001_rag_serving.sql` and provisioned the restricted login in one transaction. The TLS transaction-pooler login authenticated successfully. It returned `ready=false`, lacked access to the corpus schema, and was denied direct reads of chunk, production-view, serving-view and control rows. An owner-role query confirmed the serving view contained 32 passages. Final readback showed the switch disabled and zero recorded admissions.
- **Vercel** — Pushed `3ad7804` and its two implementation parents to `phase-6.3c-preview`. GitHub reported Vercel deployment success. A signed-out POST to the branch alias returned HTTP 401 with a Vercel sign-in challenge. The public production endpoint returned 404. [Deployment record](https://vercel.com/akki-40a5/veriscope/8X9N9FuovgMuFFJKpuMCnYBLBZtT)
- **Pending live verification** — The session lacked authenticated Vercel dashboard access and a Gemini key. The owner needs to confirm the existing Gemini project and quota, configure the branch-scoped variables, and redeploy. Verify signed-out denial and authenticated `503` on the new generated deployment URL before enabling the switch. Grounding, citation resolution, explicit abstention, stage timings and corpus scope in live responses remain unmeasured. No Gemini requests were made. [Owner Preview runbook](docs/phase-6.3b-portfolio-mvp.md#phase-63c-protected-preview)

### Configured Preview access gate

- The owner reported all four branch-scoped variables configured and deployment `veriscope-awvxtpbuw-akki-40a5.vercel.app` Ready. A signed-out POST to that exact URL returned HTTP 401 and reported Vercel Authentication enabled. A separate TLS-verified Supabase read confirmed the serving switch remained disabled with zero admissions. [Generated Preview](https://veriscope-awvxtpbuw-akki-40a5.vercel.app)
- Authenticated access is pending. The signed-out check did not reach the route, so the deployment's runtime configuration and live answers remain unverified. The smoke window is unopened and no Gemini requests have been made.

- **Authenticated preflight** — Verified the automation credential file was Git-ignored, untracked and owner-only before using it. The exact deployment again returned 401 signed out. The authenticated POST reached the app and returned HTTP 404 with `{"status":"unavailable"}`. The route returns this response when its Preview environment gate fails. Supabase statement counters confirmed it made zero admission calls, and a separate read confirmed the switch was still disabled with zero recorded admissions. No Gemini requests were made.
- **Blocker** — Check that `RAG_ENABLED` is exactly `true` for this Preview branch and that the project exposes system environment variables. After redeploying, repeat the signed-out and authenticated preflight on the new generated URL. Require authenticated `503` and a corresponding restricted-role admission function call while the switch is off before proceeding.

### Bounded live Preview smoke run

The owner corrected the Vercel variable scope to the `phase-6.3c-preview` branch. On the replacement deployment, the signed-out POST returned 401 with Vercel Authentication enabled. The authenticated preflight returned 503 with the switch off, and the restricted-role database statement counter confirmed one admission function call. Only then was the serving switch enabled. [Verified Preview deployment](https://veriscope-p37jorz8h-akki-40a5.vercel.app)

The same answerable question asked how reciprocal rank fusion combines dense and BM25 rankings. The fourth request, after the rolling minute window, asked for the exact top-k used by the OpenAI file search API. All four responses returned HTTP 200.

| Strategy and case | Result | Retrieval (ms) | Generation (ms) | Passages | Citations | Generation tokens (prompt / output / total) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Dense, answerable | Answered | 2,081 | 933 | 5 | 2 | 1,146 / 240 / 1,386 |
| BM25, answerable | Answered | 1,222 | 875 | 5 | 2 | 1,191 / 213 / 1,404 |
| Hybrid RRF, answerable | Answered with a formula transcription error | 2,293 | 805 | 5 | 1 | 1,157 / 131 / 1,288 |
| Dense, out of corpus | Explicit insufficient-evidence abstention | 2,013 | 3,423 | 5 | 0 | 1,392 / 20 / 1,412 |

- All five citation references resolved by label and chunk ID to their retrieved passages. The cited notes supported the Dense and BM25 answers and the Hybrid ranking explanation. The Hybrid answer rendered `Γ` in place of `Σ` in the RRF formula. All 20 returned passage rows matched their authorized Supabase records, including text and source metadata. All were scoped to `veriscope-technical-notes-v1`.
- The run consumed four admissions and seven Gemini requests, comprising three embeddings and four generations. Gemini reported 4,886 generation prompt tokens and 604 output tokens, totaling 5,490. Embedding and thinking token counts were unavailable. The runner disabled the switch, the authenticated route returned 503, and an independent Supabase read confirmed the switch was off with four recorded admissions.
- The public production POST returned 404 and the health endpoint returned 200. Moving environment variables only affects new deployments. If any Production deployment was built while the credentials were scoped there, the owner should redeploy production from the clean settings, verify health and the disabled route, and retire affected old deployments after checking aliases. Rotate any database password and Gemini key retained by an affected deployment and update Preview before the next inference run. Revoke the temporary Vercel automation bypass now that verification is complete. Production deployment cleanup and credential rotation were not performed in this run. [Vercel environment variable lifecycle](https://vercel.com/docs/environment-variables/managing-environment-variables) · [Vercel secret rotation](https://vercel.com/docs/environment-variables/rotating-secrets)

### Accepted Preview checkpoint and credential cleanup

The owner accepted the bounded live smoke results. Recorded the Hybrid RRF formula transcription as a known generation limitation. Rechecked the public Production endpoint and health. The POST returned HTTP 404 and the health endpoint returned HTTP 200 with `{"status":"ok"}`. An independent TLS-verified database read confirmed the serving switch was still off with four recorded admissions.

The owner actions are revocation of the temporary Vercel bypass, a clean Production redeploy, retirement of affected deployment snapshots, and rotation of the restricted Supabase password and Gemini key into Preview-only settings. These account-level changes await owner confirmation. The next engineering checkpoint is the playground UI. [Cleanup runbook](docs/phase-6.3b-portfolio-mvp.md#production-credential-cleanup)

### Production credential rotation and deployment retirement

- The owner reported revoking the temporary Vercel automation bypass and removing its local copy, and redeploying Production with corrected variable scope. Verified the local bypass file was absent. The public Production RAG POST returned 404 and health returned 200 with `{"status":"ok"}`.
- GitHub's Vercel status history for `main` reported the later rebuild `HAy24FQghcBongD3Zk5Fv2Bpt8Nr` ready at 19:23:30 IST and identified `8ZTsBEMSfA5eZh2UQyppggzaBAME`, created at 18:53:34 IST, as the only visible older candidate in the mis-scoped window. The preceding deployment predates that window. Vercel's owner dashboard must confirm the affected environment snapshot and retirement. [Later rebuild](https://vercel.com/akki-40a5/veriscope/HAy24FQghcBongD3Zk5Fv2Bpt8Nr) · [Older candidate](https://vercel.com/akki-40a5/veriscope/8ZTsBEMSfA5eZh2UQyppggzaBAME)
- Rotated the password for `veriscope_rag_api` only. The TLS transaction pooler authenticated the replacement credential, returned `ready=false`, and rejected the old password. The replacement URL is staged in a Git-ignored, owner-only local file. The serving switch remains off with four historical admissions. No Gemini requests were made.
- Pending owner actions are staging the replacement database URL and a new key from the existing Gemini project on the Preview branch only, revoking the old Gemini key, redeploying Preview, and retiring the confirmed older Production deployment. [Cleanup runbook](docs/phase-6.3b-portfolio-mvp.md#production-credential-cleanup)

### Post-retirement verification

- The owner confirmed deletion of affected Production deployment `8ZTsBEMSfA5eZh2UQyppggzaBAME`. GitHub retains its historical status entry. The latest Production build reported by GitHub remains `HAy24FQghcBongD3Zk5Fv2Bpt8Nr`. The public Production RAG route returned HTTP 404 and health returned HTTP 200 with `{"status":"ok"}`.
- Reauthenticated the rotated restricted credential over TLS and confirmed `ready=false`. The database switch remains off with four historical admissions. The temporary bypass file is absent. No inference requests were made.
- The current Preview branch URL returned HTTP 401 with Vercel Authentication enabled. The newest Preview build reported by GitHub predates the database password rotation. The owner still needs to confirm the rotated database URL and replacement Gemini key are scoped to the Preview branch, confirm revocation of the old Gemini key, and redeploy Preview with the switch off. The signed-out check established access protection without reading the deployed secrets. No live inference run is needed for this cleanup.

### Phase 6.3C closeout and 6.3D handoff

- The owner confirmed that the rotated Supabase URL and replacement Gemini key are scoped exclusively to `phase-6.3c-preview`, the prior Gemini key was revoked, and Preview was redeployed. This closes the remaining credential cleanup after the owner-confirmed retirement of the affected Production deployment and the temporary bypass.
- GitHub's Vercel status history reported the replacement Preview deployment successful at 19:36:28 IST. The latest Production record remained the clean rebuild. A TLS-verified Supabase read confirmed the serving switch was off with four historical admissions. This closeout made zero inference requests and performed zero credential rotations. [Replacement Preview](https://vercel.com/akki-40a5/veriscope/EypeeS4h9CYD5Hp81Dardjz9TC6h) · [Production rebuild](https://vercel.com/akki-40a5/veriscope/HAy24FQghcBongD3Zk5Fv2Bpt8Nr)
- **Phase 6.3D** — Build the Interactive Playground UI on the existing `/playground` page using `POST /api/rag`. Render the three strategies, answers and abstention, linked evidence and citations, stage times, and unavailable states. Preserve the evaluation dashboard and carry forward the known formula transcription limitation. Start verification with mocked responses and keep protected Preview and public enablement as separate release gates.

## Phase 6.3D — Interactive Playground UI (complete)

- **Baseline** — Started from a clean checkout at `17a3443`. Confirmed the live GitHub `phase-6.3c-preview` ref matched this revision before implementation. The Phase 6.3C API, schema and serving configuration are intact.
- **Implementation** — The playground submits a trimmed, API-validated question and the selected strategy to the same-origin RAG route. It identifies the six original VeriScope notes, renders plain-text answers with linked citations, and displays returned passages, raw-scale retrieval scores, stage timings and reported token usage. It handles abstention separately from request errors and links to the recorded evaluation dashboard.
- **Verification** — All 90 web tests passed. ESLint, TypeScript, the webpack production build and Git whitespace checks passed. The local production build returned 200 on health and 404 on the disabled RAG route. Desktop and mobile Chrome tests intercepted every query and verified input validation, strategy selection, request shape, duplicate prevention, escaped answer text, keyboard citation navigation, abstention, missing metrics, quota responses, unavailable serving, provider errors and network failures. No Gemini requests were made. Screenshots show explicitly labeled mocked results. [Desktop](docs/screenshots/playground-desktop.png) · [Mobile](docs/screenshots/playground-mobile.png)
- **Browser check** — With the local web build running on port 4327, run `node tests/playground.browser.mjs` from `apps/web` with Playwright Core and a Chromium installation. Set `VERISCOPE_PLAYWRIGHT_MODULE` and `VERISCOPE_CHROME` to use an existing external Playwright Core installation and Chrome binary. Set `VERISCOPE_SCREENSHOTS` to capture both layouts.
- **Protected Preview** — Vercel reported deployment of `03c6961` ready, and the signed-out playground redirected to Vercel Authentication. In an authenticated desktop session, the owner confirmed that the page rendered correctly, strategy and example question selection worked, and submitting a question with serving disabled displayed the unavailable state. The owner approved the visual design, completing Phase 6.3D. [Preview deployment](https://vercel.com/akki-40a5/veriscope/7nhAS3R2NwGWzCpb4B6k7pQ6ycbs)

## Phase 7.1 — Final regression and release readiness (complete)

- **Audit** — The mentor approved closure after reviewing the audit and owner evidence. The audited revision passed 319 Python tests on disposable PostgreSQL 17.12 with pgvector 0.8.2 and 90 web tests with zero failures or skips. The web runner emitted five module-type warnings. ESLint, TypeScript, the Next.js production build, dependency consistency, and Git whitespace checks passed. Desktop and mobile Chrome passed mocked playground checks and local navigation and evaluation checks. Both layouts displayed the unavailable state after a real local POST returned 404. The local health endpoint returned 200 and the disabled diagnostics POST returned 404.
- **GitHub owner verification** — No rulesets, classic branch protection rules, required status checks, or mandatory PR requirements are configured. The observed settings permit a direct non-forced fast-forward. Remote `main` was `042628a77ec08d13b4e2295702f417f0e9302b2b` and remote `phase-6.3c-preview` was `c06e8b58da5c245cbb3d45fa36e6a50c3ffe6a29`. Both matched the audited revisions. GitHub Actions CI is not configured. Carry this limitation into the final README.
- **Vercel owner verification** — Production tracks `main` with automatic domain assignment enabled. The project uses Next.js, root `apps/web`, and Node.js 24.x. The domain `veriscope-ochre.vercel.app` is assigned to Production. All four configured project environment variables are Preview-only, no shared variables are linked, and all eight release-sensitive variables in the [web environment template](apps/web/.env.example) are absent from current Production project configuration. The previously recorded clean Production deployment `HAy24FQghcBongD3Zk5Fv2Bpt8Nr` was Ready and Current. It is the intended rollback target. Confirm actual rollback availability after release.
- **Supabase owner verification** — The read-only control-table query returned exactly one row with `serving_enabled = false`.
- **Open limitations at Phase 7.1 close** — Public inference eligibility and successful live frontend-to-API answer generation were still unverified. The protected Preview's RRF formula transcription error is a generation-quality limitation. QASPER production corpus clearance and research benchmark objectives remain unfulfilled.

### Next checkpoint

Revalidate the release candidate and remote tips before preparing a new SHA-pinned fast-forward procedure. The earlier procedure pins the audited Preview tip and omits this closure commit. The separately authorized website release keeps inference disabled and verifies public navigation, health, the disabled RAG and diagnostics responses, and rollback availability. Record the release SHA, deployment URL, and smoke results, then publish the final README. Phase 7.2 separately reviews public inference eligibility, provider terms and quotas, abuse safeguards, and verification requirements. Any enablement requires explicit owner approval.

## Phase 7.2B — Protected Preview browser verification (complete)

- **Owner verification, January 1, 2027** — The owner verified Vercel Authentication and completed live frontend-to-API smoke tests on the generated host `veriscope-85x2ylc3a-akki-40a5.vercel.app` at Preview commit `c06e8b5`. Inline citation navigation worked.
- **Failure investigation** — Branch-alias requests returned HTTP 403 because the route requires the generated deployment hostname and matching origin. Requests on that generated hostname succeeded when database serving was enabled. Subsequent unavailable responses occurred while the switch was still off because it had not been re-enabled. The investigation established no retrieval implementation defect and required no code changes, credential rotations, or redeployments. [Protected Preview runbook](docs/phase-6.3b-portfolio-mvp.md#phase-63c-protected-preview)

| Strategy | Question | Retrieved passages | Retrieval (ms) | Generation (ms) | Generation tokens (prompt / output / total) | Owner-observed result |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| BM25 | Why can BM25 help retrieve passages containing rare identifiers? | 5 | 1141 | 3454 | 1312 / 124 / 1436 | Correct cited answer |
| Dense | How does cosine similarity compare a query embedding with a passage embedding? | 5 | 2159 | 4362 | 1079 / 131 / 1210 | Correct cited answer and cosine similarity formula |
| Hybrid RRF | How does reciprocal rank fusion combine rankings? | 5 | 2312 | 885 | 1147 / 243 / 1390 | Correct cited answer and RRF formula |
| Hybrid RRF | Who won the 2011 Cricket World Cup? | 5 | 2458 | 752 | 1284 / 20 / 1304 | Correct insufficient-evidence response |

- **Shutdown** — The owner disabled database serving after the test and confirmed the switch returned `false`.
- **Scope and limitations** — These four owner-confirmed smoke tests establish that the protected browser workflow worked on this deployment. Timings and token counts are individual observations. The earlier RRF formula transcription error remains a known generation-quality limitation. Public inference eligibility, QASPER production corpus clearance, and the research benchmark remain open. GitHub Actions CI is still absent.
- **Next release step** — Under separate authorization, revalidate the local release candidate and remote tips, then prepare a new SHA-pinned non-forced fast-forward for the public website with inference disabled. Confirm Production credential exclusions, the disabled database switch, and the clean rollback target before release. Verify the public routes and rollback availability afterward.

## Phase 7.3A — Final public release preflight

- **Pinned release** — Fetched GitHub refs. Local `main` at `ca3efc06f43c73e8a9a61ff4f8b20bfe1f696478` includes the Phase 7.1 and 7.2B documentation closeouts. Remote `main` at `042628a77ec08d13b4e2295702f417f0e9302b2b` is an ancestor with zero remote-only and 15 local-only commits. Remote Preview remains at `c06e8b58da5c245cbb3d45fa36e6a50c3ffe6a29`. Runtime, tests, and corpus match that audited Preview tree.
- **Verification** — Passed 319 Python tests on disposable PostgreSQL 17.12 with pgvector 0.8.2 and 90 web tests, with zero failures or skips. The web runner emitted five module-type warnings. ESLint, TypeScript, the Next.js webpack production build, offline Python dependency consistency, Git whitespace checks, both mocked Chrome viewports, and six loopback HTTP checks passed. The release diff preserves the Preview-only gates, restricted DB grants, quota and timeout bounds, diagnostics authentication, and citation checks. The redacted scan of release files, release-range history, client assets, and local web test logs found no credential matches. URI-shaped matches were template and fixture data.
- **Production and rollback** — Public Home, Playground, Evaluation, and health returned 200. A deliberately invalid RAG POST and an unauthenticated diagnostics POST returned 404. GitHub's successful Vercel status for remote `main` points to `HAy24FQghcBongD3Zk5Fv2Bpt8Nr`, matching the owner-confirmed clean Production deployment. Before release, confirm it is still Current, Production flags and credentials remain absent, and the Supabase switch remains off. After release, verify the public alias serves the approved SHA and confirm the prior deployment is selectable for rollback.
- **Documentation limits** — The README correctly scopes the six original notes and synthetic dashboard. The final README should update the Playground description, link the verified public deployment and owner Preview evidence, and record the missing GitHub Actions CI. Public inference and the QASPER benchmark remain open. The RRF transcription error remains a generation-quality limitation. Before public excerpt serving, ensure passage cards preserve source version and source link along with title and attribution, as required by the owner authorization.
- **Recommendation** — Approve the pinned website release with inference disabled, subject to separate owner approval and the Production checks above. This preflight note is outside the pinned release commit.

## Phase 7.4C — Default-disabled public inference safeguards (complete)

- **Eligibility context** — Phase 7.4A found the audited website ready for disabled serving. Phase 7.4B found a conditional path for a personal, non-commercial adult professional demo. The owner confirmed all six provider account checks. This did not resolve whether the intended public audience and free-text submissions satisfy Google's terms.
- **Implemented** — Production requires the default-off `RAG_PUBLIC_ENABLED` flag, the canonical Vercel hostname and HTTPS origin, the platform country value `IN`, and affirmative adult, professional-use, and sharing declarations. The route rejects obvious disclosures locally and opens the database only after these checks. The protected Preview request contract is preserved. The playground publishes its privacy and submission policy and requires complete evidence attribution, including the version and a pinned source URL. The existing shared admission budgets, owner switch, timeouts, and no-retry path are intact.
- **Verified** — All 319 Python tests passed against disposable PostgreSQL 17.12 with pgvector 0.8.2. The concurrent admission test ran eight separate connections per case and verified both rolling caps. All 98 web tests, lint, TypeScript, the production build, and Git whitespace checks passed. Desktop and mobile Chrome passed mocked playground checks for declarations, the linked policy, source version and links, citation navigation, abstention, and user-facing error states. A loopback Production-mode build with the flag unset displayed the disabled notice and returned 404 for RAG, while Home, Playground, Privacy, Evaluation, and Health returned 200. All six pinned GitHub note links returned HTTP 200 without credentials.
- **Independent review follow-up** — The runbook requires shutting off the shared database switch first, restoring or deploying an inference-disabled Production release, confirming its RAG POST returns 404, and verifying that previously armed URLs cannot serve inference before reopening the switch for Preview. The WAF instructions specify **Too Many Requests (429)** and require deployed verification with database serving off. The playground region error now describes IP-based eligibility. All 98 web tests, lint, TypeScript, the production build, Git whitespace checks, and mocked desktop and mobile Chrome checks passed. The loopback Production build returned 200 for health and 404 for the RAG POST with the flag unset. Provider eligibility, deployed WAF and geography verification, and an owner-authorized smoke remain pending. [Public serving runbook](docs/phase-6.3b-portfolio-mvp.md#phase-74c-public-serving-runbook)
- **Closeout** — The owner reported the independent **APPROVE** decision after all three findings were resolved. Phase 7.4C implementation is complete. Keep `RAG_PUBLIC_ENABLED` unset or `false` in Production and the shared database serving switch off. No Production settings, deployments, or database state were changed for this closeout, and no live inference calls were made.
- **Next checkpoint** — Resolve provider eligibility for the intended adult professional audience and free-text submission policy. In a separately authorized deployment, verify the canonical domain, actual execution region, trustworthy Vercel country enforcement, deployed WAF HTTP 429 with database serving off, and the inference-disabled rollback target. A capped smoke and sustained public rollout each require separate owner approval. [Public serving runbook](docs/phase-6.3b-portfolio-mvp.md#phase-74c-public-serving-runbook)

## Phase 7.4D.2 — Production deployment with public inference disabled (complete)

- **Preflight and rollback** — The owner confirmed that `RAG_PUBLIC_ENABLED` was absent from Vercel Production and the shared `veriscope_rag.control` switch returned `enabled=false`. The authenticated Vercel dashboard showed the deployment for `ca3efc06f43c73e8a9a61ff4f8b20bfe1f696478` as Ready, Production, and Current on the canonical domain. The owner approved it as the inference-disabled rollback target. GitHub showed no active branch rules for `main`. [Rollback deployment](https://vercel.com/akki-40a5/veriscope/76GWspnAsLFroSuGDS1avTPVQBia)
- **Deployment** — Fast-forwarded `origin/main` without force to the exact reviewed `df58b0b78df4b03742a997ba220975e4cf063ea1` and verified the live remote ref. Vercel reported successful completion for that commit at 18:05:40 UTC on January 1, 2027. [Production deployment](https://vercel.com/akki-40a5/veriscope/DTr5yuo7VNGRtegT71QiHxUKxfZE)
- **Canonical domain verification** — Home, Playground, Evaluation, Privacy, and `GET /api/health` returned HTTP 200. The Playground displayed the Phase 7.4C submission controls and the disabled-query notice. The new Privacy page returned 200 after returning 404 before the release. Health returned `{"status":"ok"}`. A POST with an empty JSON object to `/api/rag` returned HTTP 404 with `{"status":"unavailable"}`. No Vercel configuration or database state was changed, and no live inference calls were made. [Canonical site](https://veriscope-ochre.vercel.app/)
- **Remaining launch gates** — Resolve provider eligibility for the intended audience and free-text submission policy. Verify execution region, trustworthy deployed country enforcement, and edge WAF HTTP 429 with database serving off. Reconfirm provider access and quota headroom before a separately authorized capped smoke. Complete the mandatory Production disarming after the smoke and obtain separate approval for sustained public inference. [Public serving runbook](docs/phase-6.3b-portfolio-mvp.md#phase-74c-public-serving-runbook)

## Phase 7.4D.3 — Public inference launch preflight (pending)

- **Owner evidence** — The owner reported that Production credentials were configured and the deployment was rebuilt, with health returning HTTP 200 and the disabled RAG POST returning HTTP 404. Vercel WAF was enabled for `POST /api/rag` with a limit of four requests per 60 seconds per client IP and the HTTP 429 action. Ten consecutive requests returned five HTTP 404 responses followed by five HTTP 429 responses. This confirmed enforcement without establishing the fifth-request cutoff required by the runbook.
- **Independent disabled-route probe** — On January 1, 2027, at 18:26:04–18:26:06 UTC, six empty JSON POSTs from one IPv4 client after at least 62 quiet seconds returned `404, 404, 404, 404, 404, 429`. The first five returned `{"status":"unavailable"}` and `bom1::iad1::…`, confirming Mumbai ingress and execution in the Gemini-supported US region `iad1`. The sixth returned `bom1::…` with HTTP 429. The fifth remains an application response, so the WAF cutoff is unresolved. Correlate request `bom1::iad1::w2qrm-1798827966033-e91e0a762e0d` and blocked request `bom1::svpxj-1798827966388-b4f66d629c74` with the published rule and counting window in Vercel Firewall. [Vercel request tracing](https://vercel.com/blog/life-of-a-vercel-request-navigating-the-edge-network#inspecting-requests-a-behind-the-scenes-look) · [Gemini available regions](https://aistudio.google.com/docs/available-regions)
- **Remaining gates** — Resolve the WAF cutoff, record the provider audience and free-text submission eligibility decision, and verify current model access and quota on the Production key's Gemini project. Under separate authorization, check India and non-India traffic on the flag-on deployment with the database switch still off. Confirm that a caller-supplied `X-Vercel-IP-Country: IN` cannot admit a non-India request and that the execution region remains supported. The empty POSTs could not reach Supabase or Gemini. No configuration or database state changed, and no live inference calls were made. A capped live smoke and sustained rollout require separate authorization. [Public serving runbook](docs/phase-6.3b-portfolio-mvp.md#phase-74c-public-serving-runbook)

## Phase 7.4D — Preset-only Production candidate

- **Implementation** — The owner approved local implementation of preset-only Production requests. The server rejects unapproved question text before database admission and uses the canonical matched preset for both retrieval and model requests. The public form offers four choices, while protected Preview retains custom questions and the original request fields.
- **Submission scope** — Reviewed the four prompt literals for personal, sensitive, confidential, or third-party source material. Three are general technical questions supported by the notes. PostgreSQL autovacuum is deliberately outside the corpus and reserved as the abstention case. Verified the manifest and all six files against the hashes and pinned revision in the owner authorization. That authorization covers Supabase storage, Gemini processing and attributed excerpts under applicable terms. The adult professional audience and public launch gates remain open. [Owner authorization](corpora/veriscope-technical-notes/owner-authorization.json) · [Gemini unpaid terms](https://aistudio.google.com/docs/terms#unpaid-services)
- **Verification** — All 22 focused route and playground tests, ESLint, TypeScript, and isolated Next.js builds for Production and Preview passed. Mocked desktop and mobile Chrome verified preset selection, submission, attribution and abstention. A separate mocked Preview check verified editable custom questions and the original two-field payload. Loopback Production returned HTTP 404 for the disabled RAG route. No configuration, database state, or deployment changed and no live inference calls were made.
- **Next checkpoint** — Obtain separate authorization for a default-off deployment, verify the effective WAF cutoff at the proposed configuration, confirm model quota and provider audience eligibility, and verify geography with the database switch off. Keep serving off until the explicitly authorized capped smoke. [Serving runbook](docs/phase-6.3b-portfolio-mvp.md#phase-74c-public-serving-runbook)

## Phase 7.4D — Bounded smoke preflight

- **Deployed safeguards** — The preset-only release `935b3206f0e6df9f8a077968783372f359e26cf5` passed the default-off deployment checks. With WAF configured at three POSTs per minute per IP, an independent fresh-window probe returned `404, 404, 404, 429`. The owner subsequently confirmed the reviewed release was armed with the shared database switch still `false`. From verified NL egress, both the normal request and the request carrying a caller-supplied India country header returned `403 region_unavailable`. A valid preset request from verified IN egress returned `503 unavailable`, and its `x-vercel-id` showed `iad1` function execution. [Preset-only deployment](https://vercel.com/akki-40a5/veriscope/6gCCJC89VzP5JjHtARMeDQUVLoB2)
- **Audience and quota assessment** — The owner confirmed the operator is 21 and the actual presentation and distribution are focused on adult technical recruiters and engineering professionals. Those facts support the adult professional audience requirement for the bounded smoke with the approved presets. The owner verified the Gemini Free limits for Gemini 3.5 Flash-Lite (15 RPM, 250,000 input TPM, 500 RPD) and Gemini Embedding 2 (100 RPM, 30,000 input TPM, 1,000 RPD). Against the 28-day daily peaks of 29 generation and 56 embedding requests, the smoke budget of four generation and three embedding attempts leaves 467 and 941 daily requests respectively. Use a quiet project window and confirm current usage before starting. [Gemini terms](https://aistudio.google.com/docs/terms#age-requirements) · [Quota scope and limits](https://aistudio.google.com/docs/rate-limits)
- **Authorization and status** — The owner authorized only the capped four-case smoke, conditional on the audience and quota checks. The smoke has not run. Keep unrelated callers and Preview traffic out of the shared admission window. Turn off the database switch and durably disarm Production immediately after the smoke or an abort. Sustained serving requires separate approval. [Serving runbook](docs/phase-6.3b-portfolio-mvp.md#smoke-closeout-and-emergency-stop)

- **Aborted smoke and recovery** — The owner reported WAF 403 for Dense and BM25 and HTTP 429 for Hybrid, with no successful inference observed. The temporary IP deny rule continued to block traffic after India egress was confirmed. Shutdown and durable disarming are pending owner confirmation. The revised runbook proposes a separately approved short public smoke under the existing quotas and safeguards. The four-case operator budget and global 3-per-minute and 20-per-day admission caps remain distinct. No new isolation rule was configured. [Recovery procedure](docs/phase-6.3b-portfolio-mvp.md#recovery-after-the-aborted-production-smoke)
- **Public retry authorized** — The owner accepted shared-quota contention and authorized one public smoke of at most five minutes and four owner requests, conditional on verified shutdown and current quota headroom. The browser sequence and cutoff are recorded in the recovery procedure. The retry has not run. Sustained activation requires separate approval. [Recovery procedure](docs/phase-6.3b-portfolio-mvp.md#recovery-after-the-aborted-production-smoke)
- **Free-text restoration candidate** — The owner confirmed the preset smoke produced all four expected results and the database switch is `false`. Restored the previous free-text interface, request validation and local disclosure screening. Presets remain as examples. The 22 focused tests, lint, TypeScript, Production build, and mocked desktop and mobile Chrome checks passed. Local flag-off RAG returned 404. No deployment or live inference was performed. The preset evidence does not verify public free-text serving. Before authorization, review how the public submission flow meets Google's unpaid-service data prohibition and submission-rights requirements. [Gemini unpaid terms](https://aistudio.google.com/docs/terms#unpaid-services) · [Google submission terms](https://developers.google.com/terms#b_submission_of_content)
- **Free-text Production deployment, inference disabled** — GitHub `main` advanced without force to `7c83541ac88e9ab7996b23da447e6e3fb0552fc4`. Vercel reported success. The canonical Playground and Privacy pages returned HTTP 200 and showed the editable field, optional examples, disabled notice and disclosure policy. Health returned `200` and an empty RAG POST returned `404 unavailable`. The database switch was left untouched at the owner-confirmed off state. Before activating, verify retirement of armed deployments and resolve compliance for arbitrary submissions under the unpaid-service terms. [Vercel deployment](https://vercel.com/akki-40a5/veriscope/F75iz3QDch875UKgqrrKbizGFK7n)
- **Retirement evidence** — The owner confirmed deletion of Vercel deployments `GnYYdN4JGifwNXbBF2rYoeFmiibq`, `2MBUhUy2FKpd3PwwoZw6gYbeZKUp`, `CyyE3pLCTSsLg4VeWqdxrinxMCoQ`, and `EFx6obxEcapjgBEGfdyTZ722uiei`. The verified flag-off free-text deployment `F75iz3QDch875UKgqrrKbizGFK7n` was preserved and the shared Supabase switch remains off. No other armed deployments are known from the recorded history. This is owner-reported retirement evidence, not an authenticated inventory. The next step is an operator-only free-text smoke followed by disarming. Public free-text activation remains subject to submission-policy review and explicit approval.
- **Current handoff** — Production remains on the flag-off free-text release `7c83541` by the latest recorded evidence. The four preset cases passed per the owner. The one-question free-text smoke and sustained public inference are pending. Keep both serving switches off until the applicable activation gates are met. For the authorized operator-only smoke, verify temporary isolation with the database switch off, redeploy the reviewed SHA with only the Production flag on, and confirm the operator reaches `503` while other callers are denied. Enable the database switch only for one approved non-sensitive custom question, then immediately disable it, restore the flag-off release, verify canonical RAG `404`, and retire the armed smoke deployment. Before sustained public activation, resolve how arbitrary submissions will comply with Gemini's unpaid-service data prohibition and submission-rights requirements, then obtain explicit approval. [Serving closeout](docs/phase-6.3b-portfolio-mvp.md#smoke-closeout-and-emergency-stop)

## Phase 7.4D.4 — Preset-only public MVP implementation

- **Scope decision** — The owner approved sustained public preset-only inference for adults using the demo for professional purposes in India. Arbitrary public free-text submission remains out of scope.
- **Implementation** — Production now exposes only four exact reviewed questions, rejects every other question before database or Gemini access, and sends canonical preset text upstream. The public UI uses a preset dropdown. Protected Preview retains custom-question support. Existing declarations, India-region checks, host/origin checks, citation validation, database admission, rate limiting, and kill switches remain in place.
- **Verification** — The 98 web tests, ESLint, Next.js typecheck, and webpack production build pass. The Python and Supabase suites pass 299 tests with 20 environment-dependent skips. Git whitespace checks pass.
- **Free Tier disclosure** — The privacy page now explains that Gemini Free Tier may use submitted prompt and response content to improve Google products and machine learning technologies and that human reviewers may read or annotate it.
- **Operational configuration** — The live edge WAF limit is 2 POST requests per 60 seconds per IP, with 429 beginning on the third request. The database remains limited to 3 admitted requests per minute and 20 per 24 hours.
- **Closeout state** — No repository implementation change was made during the production evidence closeout. Sustained public preset-only inference is enabled by the owner-verified deployment, subject to the documented provider-compliance and deployment-inventory limitations.

## Phase 7 — Scoped preset-only public MVP complete

- **Live release** — The owner confirmed Production commit `aaf5fd9` on deployment `9Hi1kovh5` and the sustained preset-only public MVP at https://veriscope-ochre.vercel.app.
- **Live serving** — All three retrieval strategies successfully generated live grounded answers. The owner manually verified citation navigation. Every smoke request retrieved five passages.
- **Production smoke measurements** — These are individual smoke measurements using different questions, not controlled comparative benchmarks:
  - Dense: retrieval 1911 ms, generation 3521 ms, generation tokens 1252.
  - BM25: retrieval 1128 ms, generation 921 ms, generation tokens 1243.
  - Hybrid RRF: retrieval 2523 ms, generation 2849 ms, generation tokens 1346.
- **Regional and edge controls** — A non-India request returned HTTP 403 `region_unavailable`. The public WAF is configured for 2 POST requests per 60 seconds per IP, with HTTP 429 observed beginning on the third request. The direct deployment URL returned HTTP 302 to Vercel authentication.
- **Provider scope** — The Gemini project remains on Free Tier.
- **Preserved safeguards** — The existing 3-admitted-request-per-minute and 20-per-24-hour database limits and the emergency `veriscope_rag.control` kill switch remain in place.
- **Scoped limitations** — Public input is limited to four approved questions and the six original authorized technical notes. The audience is adult professional users in India. The evaluation remains synthetic rather than a full research benchmark, free-text public input remains deferred, and QASPER has no full public evaluation.
- **Outstanding review items** — Provider-compliance obligations remain subject to final review, and the completeness of the Vercel deployment inventory has not been established. These limitations do not retract the owner-confirmed live preset-only release.
