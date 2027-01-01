# VeriScope architecture decisions

A **Proposed** entry records a design choice awaiting verification. An **Accepted** entry records a project requirement or an adopted design choice. Implementation evidence belongs in PROGRESS.md.

## ADR-001 — Monorepo layout

- **Status** — Accepted for the repository layout.
- **Context** — The web app and offline tooling share corpus, retrieval, and evaluation contracts.
- **Decision** — Keep `apps/web/` and `pipeline/` in one repository. Track small, sanitized evaluation artifacts when their terms permit redistribution.
- **Rationale** — Changes to artifact schemas and their consumers can be reviewed together.
- **Trade-offs** — Python and JavaScript need separate tooling and CI checks. Shared interfaces still need stable formats and versioning.

## ADR-002 — Serverless online serving

- **Status** — Accepted for the initial deployment. The owner verified production runtime and connectivity. [Phase 1.3 production evidence](PROGRESS.md#owner-provided-production-evidence)
- **Context** — The public MVP must avoid an always-running application backend and self-hosted large models.
- **Decision** — Deploy the Next.js app and server-side routes on Vercel. Use the deployed runtime to smoke-test database and model connectivity before implementing RAG.
- **Rationale** — One deployment can serve the UI and API while keeping service credentials server-side.
- **Trade-offs** — Function duration, cold starts, upstream latency, and quota limits constrain work per request. Public access requires abuse controls.

## ADR-003 — Offline Python workloads

- **Status** — Proposed.
- **Context** — Ingestion, embedding, indexing, and experiments run in batches. Interactive requests have tighter execution budgets.
- **Decision** — Run these workloads and evaluations through offline Python tooling. Serve prepared indexes and measured evaluation artifacts through the web app.
- **Rationale** — Batch processing stays outside the request path and can be reproduced with recorded inputs and configurations.
- **Trade-offs** — The pipeline and web app need compatible storage schemas and artifact formats. Index refreshes require a documented update process.

## ADR-004 — Evaluation integrity

- **Status** — Accepted project requirement.
- **Context** — Shared data and repeated tuning can invalidate comparisons between retrieval and generation configurations.
- **Decision** — Measure retrieval and generation separately. Use development examples for tuning and a held-out split for final comparisons. Record split membership, check for paper overlap, keep evaluation labels out of indexes and prompts, and publish only measured results.
- **Rationale** — Independent scores help identify whether a failure comes from evidence retrieval or answer generation. Recorded splits and settings make the results auditable.
- **Trade-offs** — Holding out examples reduces tuning data. Reproducibility requires run metadata and fixed comparison settings.

## ADR-005 — External services

- **Status** — Accepted as the initial managed stack based on the owner-run production smoke check. Sustained quotas and public-serving capacity remain unverified. [Phase 1.3 production evidence](PROGRESS.md#owner-provided-production-evidence)
- **Context** — The MVP needs public hosting, persistent vector search, embeddings, and answer generation without operating model infrastructure.
- **Decision** — Use Vercel for deployment, Supabase PostgreSQL with pgvector for storage and vector search, and Gemini APIs for embeddings and generation. Verify quotas and costs before serving public RAG traffic.
- **Rationale** — Managed services cover the proposed deployment and retrieval needs with a small operational footprint.
- **Trade-offs** — Provider limits and model availability can constrain corpus size and public traffic. Embedding model changes may require reindexing. Paid infrastructure requires explicit approval.

## ADR-006 — Initial Gemini models

- **Status** — Accepted for initial implementation, subject to future evaluation.
- **Decision** — Use `gemini-embedding-2` for embeddings at 768 dimensions and `gemini-3.5-flash-lite` for generation. The local diagnostic uses Gemini Developer API `v1beta` with `google-genai==3.12.0` and `httpx2==2.18.4` on Python 3.13.5.
- **Rationale** — The dedicated free-tier project returned each exact model ID and advertised the required operation. The selected embedding model returned a valid 768-dimensional vector and the selected generation model returned the expected text. `gemini-embedding-001` and `gemini-3.1-flash-lite` remain alternatives based on discovery. [Phase 1.1 results](PROGRESS.md#phase-11--gemini-api-verification-completed)
- **Observed quotas** — On December 31, 2026, Google AI Studio showed 100 requests per minute, 30,000 tokens per minute, and 1,000 requests per day for each embedding candidate. It showed 15 requests per minute, 250,000 tokens per minute, and 500 requests per day for each generation candidate.
- **Trade-offs** — Sustained quota behavior, production rate limiting, retrieval quality, and generation quality remain unverified. Model quality will be evaluated against the project's retrieval and generation baselines.

## ADR-007 — Dense retrieval similarity metric

- **Status** — Accepted for initial dense retrieval. Retrieval quality remains unevaluated.
- **Decision** — Use cosine similarity for dense retrieval over 768-dimensional vectors from `gemini-embedding-2`. Rank ascending by pgvector cosine distance and calculate similarity as `1 - distance`.
- **Rationale** — Cosine similarity compares vector direction independently of magnitude. The owner-run diagnostic verified the expected ranking and cosine values after a temporary-table round trip. [Checkpoint 1.2 results](PROGRESS.md#phase-12--supabase-and-pgvector-verification-completed)

## ADR-008 — Local Supabase database configuration

- **Status** — Accepted and verified for the Supabase Free project in Mumbai (`ap-south-1`). Checkpoint 2.2 verified the session-pooler hostname and certificate with the dashboard CA. [Checkpoint 2.2 progress](PROGRESS.md#checkpoint-22--corpus-storage-verified-on-supabase)
- **Decision** — Use PostgreSQL 17.12 with pgvector 0.8.2 in the `extensions` schema as the verified baseline. For local owner operations, connect through the Supabase session pooler using pinned Psycopg 3 and its bundled libpq wheel with `sslmode=verify-full` and the dashboard CA configured through `PGSSLROOTCERT`. Read `SUPABASE_DB_URL` from the environment or a single assignment in the ignored root `.env`. Use schema-qualified pgvector operations and a single transaction with explicit rollback and connection cleanup for probes. Report observed database versions so managed patch upgrades can be recorded.
- **Rationale** — The wheel supports the project's Python 3.13 environment without a system libpq install. The diagnostic can use PostgreSQL casts and text output for three synthetic vectors with the standard library. A single transaction keeps temporary table creation, writes, and reads on the same backend.
- **Trade-offs** — Local owner operations require the configured Supabase CA. The separate Vercel diagnostic verified the transaction-pooler path with certificate and hostname verification in the owner-run smoke check. [PostgreSQL SSL modes](https://www.postgresql.org/docs/17/libpq-ssl.html#LIBPQ-SSL-PROTECTION)

## ADR-009 — Web application foundation and Node.js target

- **Status** — Adopted for the application foundation. The owner confirmed the deployed homepage and health route and verified Node.js 24.x in production function logs.
- **Decision** — Use Next.js App Router, React, TypeScript, Tailwind CSS through PostCSS, and ESLint in `apps/web/`. Pin direct dependencies and retain the npm lockfile. Select Node.js `24.x` in `package.json` to align local development with the intended Vercel runtime. Use a static landing page and a Node.js `GET /api/health` handler that returns `{"status":"ok"}` as a process-level smoke check. [Vercel Node.js versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions)
- **Rationale** — App Router serves the page and the health handler in one application. Vercel supports the selected Node.js major. ESLint 10 uses the Next.js Core Web Vitals plugin directly because some plugins bundled in `eslint-config-next` still declare ESLint 9 peer ranges. TypeScript 6.0 satisfies the `typescript-eslint` compiler support range. [Next.js ESLint configuration](https://nextjs.org/docs/app/api-reference/config/eslint), [ESLint version support](https://eslint.org/version-support/)
- **Build tool** — Use Next.js's built-in webpack mode for development and production builds. Turbopack's PostCSS worker could not bind a local socket in the verification environment. The webpack build succeeded there without an additional bundler dependency. [Next.js CLI](https://nextjs.org/docs/app/api-reference/cli/next)
- **React linting** — Apply the `eslint-plugin-react-x@5.30.10` recommended TypeScript preset to application source. It supports the automatic JSX runtime. Use `eslint-plugin-react-hooks@7.1.1` for the Rules of Hooks error and exhaustive dependencies warning, with the two equivalent React X rules disabled to avoid duplicate diagnostics. The published React X peer ranges are `*` for ESLint and TypeScript. The Hooks plugin includes `^10.0.0` in its ESLint peer range. Both installed with strict peer checking under ESLint 10.17.0 and Node.js 24.15.0. [React X metadata](https://registry.npmjs.org/eslint-plugin-react-x/5.30.10), [React Hooks metadata](https://registry.npmjs.org/eslint-plugin-react-hooks/7.1.1)
- **Trade-offs** — Vercel manages the Node.js patch version. Local checks exercise macOS on Apple Silicon. The owner-run production diagnostic observed Node.js v24.24.0 in Vercel function region `iad1` and verified service connectivity.

## ADR-010 — Temporary deployed connectivity diagnostic

- **Status** — Task #013 independently approved the implementation with minor issues. Task #014 addressed both correctness findings. The owner verified authenticated production connectivity and confirmed diagnostic retirement. Repository cleanup removes the temporary configuration warnings and reason codes. [Phase 1.3 production evidence](PROGRESS.md#owner-provided-production-evidence)
- **Decision** — Use an explicitly enabled, Node.js-only `POST /api/internal/diagnostics`. Authenticate a random 256-bit bearer token with a constant-time comparison for valid token lengths. Reject incomplete or invalid configuration with a sanitized HTTP 503 and no configuration log. Check configuration before issuing fixed probes, hold the instance-local guard until both probes settle, and return bounded POST results with `no-store`. Gemini uses the same v1beta REST operations, fixed prompts, models, dimensions, and 128-token generation limit as the verified Python diagnostic. The deployed generation probe requires both `finishReason: "STOP"` and the expected text.
- **Gemini credential** — Treat the key as opaque. Require a nonempty value and reject whitespace, control characters, and characters Fetch cannot encode as header bytes. Send the original value in `x-goog-api-key` to the fixed Google HTTPS endpoints with redirects blocked. Google determines authentication validity. The former character allowlist rejected the owner's whitespace-free, 53-character credential and caused a production 503 with `GEMINI_API_KEY_INVALID_FORMAT`. Google returned HTTP 200 for the owner's direct authenticated `v1beta/models` request with the same key. [Verification evidence](PROGRESS.md#gemini-credential-validation-fix)
- **Database** — Use Supavisor shared transaction mode on port 6543. The endpoint works over IPv4 on the Free plan. Session mode on port 5432 holds a backend for the client session and remains the choice for the existing Python diagnostic. Direct Free-plan connections require IPv6, and the dedicated pooler requires a paid plan. Transaction mode has separate client connection and backend pool limits. Only one client is opened per authorized run. Instance-level overlap protection still permits concurrency across instances and deployments. [Supabase connection methods](https://supabase.com/docs/guides/database/connecting-to-postgres) · [Supabase pooling and limits](https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits)
- **Driver** — Pin `pg@8.23.1` and `@types/pg@8.23.1`. The pure JavaScript client supports explicit TLS options, sequential simple queries, connection and query timeouts, and explicit close. Postgres.js has a smaller footprint and can use `prepare: false` with sequential queries. The pinned node-postgres client provides separate connection and query timeouts and a socket lifecycle that can be bounded with a deadline. The Supabase Data API would require an exposed database function or similar schema work for this probe. Vercel documents warm pool reuse and `attachDatabasePool` for sustained traffic. This temporary check closes its single client before responding, avoiding an idle pool retained by a frozen invocation. [node-postgres client](https://node-postgres.com/apis/client) · [Supabase transaction mode](https://supabase.com/docs/guides/database/connecting-to-postgres#transaction-mode-limitations) · [Vercel pool management](https://vercel.com/docs/functions/functions-api-reference/vercel-functions-package#database-connection-pool-management)
- **Transport and SQL** — Require TLS 1.2 or newer with the Supabase CA and hostname verification. Parse the URI into separate fields so URI parameters cannot override TLS settings. Authenticate, run sequential unnamed SQL in a read-only transaction, set `statement_timeout` locally, and check PostgreSQL version, the extension catalog and synthetic cosine distances. The transaction uses no persistent session settings, user tables, or named prepared statements. Connection and individual query deadlines are five seconds, the server-side SELECT timeout is three seconds, and the database operation has a twelve-second socket deadline plus bounded cleanup. Gemini requests each have a ten-second deadline and a 64 KiB decoded body limit. Vercel caps the invocation at twenty seconds. [Supabase TLS verification](https://supabase.com/docs/guides/platform/ssl-enforcement#a-note-about-postgres-ssl-modes) · [node-postgres TLS](https://node-postgres.com/features/ssl) · [Vercel function duration](https://vercel.com/docs/functions/configuring-functions/duration)
- **Trade-offs** — The diagnostic opens a cold database connection per run. The guard limits overlap within one warm function instance. Separate instances and deployments can run probes concurrently. A short owner-only window is sufficient for this check. Accept the framework-generated unsupported-method responses without `no-store` because they expose no diagnostic data and cannot invoke providers. Defer the Node.js module-type warning from the offline test runner. [Owner verification and retirement](PROGRESS.md#owner-run-deployment-verification)

## ADR-011 — QASPER corpus rights and split policy

- **Status** — Accepted for the public-corpus rights gate, evaluation split policy, and baseline chunking. The local audit and ingestion implementation are verified. Production corpus clearance remains pending. [Checkpoint 2.1 follow-up](PROGRESS.md#follow-up--local-audit-ingestion-and-rights-screening)
- **Decision** — Audit QASPER v0.3.0 locally. Require reviewed evidence for the exact source version, author attribution, included material, and provider terms before building the production corpus. Accept CC BY 4.0, CC BY 3.0 Unported, or CC0 1.0 as the initial paper-level allowlist. Exclude ambiguous terms, distribution-only arXiv licenses, and terms containing NC, ND, or SA under the MVP policy. Admitting a license family to the allowlist starts the review. The reviewer also checks the rights needed for external processing and public excerpts.
- **Rationale** — Ai2 lists QASPER under CC BY 4.0 and describes the underlying papers as carrying CC BY family licenses. The release schema lacks version-specific license and attribution fields for the papers. A rights-cleared test paper's source text may be indexed. Keep its questions, reference answers, and evidence annotations outside the retrieval artifacts and development workflow, and use test questions only as queries during final evaluation.
- **Implementation** — Rank paper IDs within each official split by SHA-256 of `veriscope-qasper-v1:<paper_id>`, breaking ties by paper ID. Screen the first ten per split. The build ranks cleared papers by the same rule, with a configurable limit of ten per split. Match reviewed records to the pinned archives and exact normalized paper fingerprint, then record the selected IDs and artifact hashes. Keep ordered abstract and body sections separate, with a configurable 400-word maximum and 60-word overlap. Preserve original paragraph indices and character offsets, prefer paragraph ends when the window can advance, and retain evidence separately for evaluation. Figures, tables, and captions are outside the text baseline.
- **Review safeguards** — Require explicit approvals for public excerpts, Gemini processing, and Supabase storage in the owner-reviewed manifest. Keep evidence notes in that manifest. Export scoring records only on request to a directory outside the corpus output.

## ADR-012 — Corpus-scoped PostgreSQL storage

- **Status** — Accepted. The owner-authorized migration and synthetic rollback verifier passed on the intended Supabase project. Durable persistence and concurrent loads passed on disposable PostgreSQL 17.12 with pgvector 0.8.2. [Checkpoint 2.2 progress](PROGRESS.md#checkpoint-22--corpus-storage-verified-on-supabase)
- **Decision** — Use versioned, owner-applied SQL and pinned Psycopg. Store corpora, documents, and chunks in a private schema with composite relationships scoped by corpus ID. Reuse original source and chunk identifiers across releases. Treat the normalized artifacts and owner-review digest as immutable under a corpus ID. Auditability comes from hashes and source provenance. The production adapter validates by replaying the existing QASPER build and the fixture adapter accepts the project's original synthetic passages.
- **Access** — Enable RLS with no access policies and revoke privileges from Supabase API roles and PUBLIC. Owner credentials remain offline. Future server retrieval should use a dedicated role with schema USAGE and SELECT only on the filtered, security-barrier production view. The view uses the owner's base-table privileges. Enforce an explicit corpus allowlist in server retrieval. Keep browser and Data API access disabled for this schema. The table owner and other privileged principals are trusted. [PostgreSQL row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) · [PostgreSQL view behavior](https://www.postgresql.org/docs/17/sql-createview.html)
- **Vectors** — Reserve nullable `extensions.vector(768)` with model, configuration, and embedded content hash. Require content consistency on write and exact model and configuration matching at retrieval. Use exact cosine search as the initial baseline. [ADR-007](#adr-007--dense-retrieval-similarity-metric)

## ADR-013 — Resumable embedding configuration

- **Status** — Accepted and verified with original synthetic fixtures. Production corpus clearance remains pending. [Checkpoint 2.3](PROGRESS.md#checkpoint-23--embedding-generation-and-persistence)
- **Decision** — Set `output_dimensionality=768` for `gemini-embedding-2` on Gemini Developer API v1beta. Use the documented `title: {title} | text: {content}` document format and `task: search result | query: {content}` query format. This model supports task instructions through text formatting. Persist both templates and the API version and dimensions in the configuration JSON. [Google embedding configuration](https://aistudio.google.com/docs/embeddings#task-types-embeddings-2)
- **Persistence** — Match stored records against the replayed corpus or the explicitly designated built-in fixture. Lock and recheck the relevant rows before each submission. Commit one validated vector at a time with its model, configuration, and stored passage hash. Compatible vectors survive interrupted runs and concurrent reruns reuse completed work.
- **Trade-offs** — One input per request simplifies retry accounting and bounds work lost on interruption. The per-run request budget counts retries. Project-wide quota use and sustained throughput remain unmeasured.

## ADR-014 — Offline retrieval strategies

- **Status** — Accepted for offline retrieval and synthetic integration checks. Parameter selection and serving performance remain open.
- **Decision** — Apply the production view's rights filter and select one explicit corpus. Match vectors against the active embedding model, full configuration, and current content hash for the shared candidate set. Use exact pgvector cosine distance, passage-text BM25 with provisional `k1=1.5` and `b=0.75`, and one-based RRF with provisional `rrf_k=60` and 50 candidates per component. Use the corpus-scoped chunk ID for fusion and stable ties.
- **Trade-offs** — Shared eligibility makes partial embedding runs visible to lexical retrieval too. BM25 builds query-term postings in memory per request, with corpus scale and serverless serving unmeasured. The CLI uses the offline owner connection. Future serving requires a dedicated view-only role and corpus allowlist.

## ADR-015 — Offline grounded answer generation

- **Status** — Accepted for the offline MVP and verified on original synthetic text. [Phase 4 evidence](PROGRESS.md#phase-4--grounded-answer-generation)
- **Decision** — Use the Phase 3 retrieval interface and rights-filtered view. Serialize whole passages with consecutive context labels under a UTF-8 byte budget. Put the question and evidence in the Gemini user message as JSON data and set grounding rules in the system instruction. Request typed status and individually cited claim objects from `gemini-3.5-flash-lite`. Validate the payload and resolve citation metadata from the supplied context locally. Render citation markers after validation.
- **Reliability** — Reuse the embedding retry policy for generation with independently counted attempts. Report abstention separately from provider, retrieval and validation failures. Record per-stage latency and nullable provider usage. Skip generation for empty evidence.
- **Trade-offs** — The byte budget is a reproducible request-size bound. Whole-passage packing may skip an oversized passage. Local checks guarantee citation reference integrity. Claim support, resistance to other prompt injection attempts, and answer quality on a rights-cleared research corpus require evaluation.

## ADR-016 — Offline evaluation protocol and result schema

- **Status** — Accepted for Phase 5. The research benchmark is pending corpus rights clearance. [Phase 5 progress](PROGRESS.md#phase-5--automated-evaluation-framework)
- **Decision** — Evaluate a versioned local scoring dataset against one explicit corpus snapshot. Resolve gold evidence using stored document and paragraph provenance. Use the intersection of successfully scored retrieval cases for headline comparisons, and record per-strategy scores, exclusions and coverage. Reuse query embeddings across dense and hybrid and rank each strategy once per question. Keep development and held-out scoring separate.
- **Generation** — Reuse the existing grounded answer path and structured claims. Report deterministic exact match and token F1, citation reference checks, and abstention with explicit failure coverage. An optional structured Gemini judge separates reference-based correctness from support based on supplied passages and the cited subset. Record the rubric version, judge coverage and unavailable values.
- **Operations** — Write sanitized, versioned JSON locally. Record dataset and corpus fingerprints, Git state, configuration, actual provider attempts and reported token usage. Synthetic writes use rollback fixtures with production-view and absence checks. Use the existing provider retry limits and one shared attempt cap across embedding, generation and judging.
- **Trade-offs** — Common-cohort scores describe cases with valid mappings and successful retrieval in every selected strategy. Coverage shows where that cohort shrinks. Reused embeddings change measured retrieval latency, and remote model responses can vary at fixed settings. Research runs require rights and scoring review before results can be published.

## ADR-017 — Static public product and evaluation artifacts

- **Status** — Accepted for the initial public release in Phase 6.2. The recorded synthetic playground is the fallback under ADR-018.
- **Decision** — Retain Python as the authoritative ingestion, retrieval, generation, and evaluation engine. Use a credential-free Next.js frontend with statically rendered product routes. Use the existing service routes for their established health and diagnostic roles. Public live querying remains gated.
- **Publication** — Project the three reviewed original synthetic runs through the shared schema-v1 allowlist. Keep Git state, dataset and corpus fingerprints, configuration, evaluation coverage, and recorded aggregate metrics. Keep question-level records and private identifiers local. Decode and validate at runtime, and show an unavailable state when a run fails validation. Keep test, development, live-provider, and mocked measurements separate.
- **Presentation** — Use a dark-first shared shell, self-hosted Geist typography, and Recharts for interactive retrieval comparisons with exact-value tables. Show small-sample and synthetic-run context alongside results. Local citation validation covers reference integrity. Research benchmark publication requires a cleared corpus and a verified evaluation protocol.

## ADR-018 — Authorized live research playground

- **Status** — Historical feasibility proposal. The portfolio serving target and runtime decision are recorded in ADR-019.
- **Corpus proposal** — Review original prose from five ACL proceedings editions. Bind owner approval to exact source bytes and retained passages, and resolve each intended service use. Keep QASPER clearance and research evaluation separate. [Candidate review](docs/phase-6.3a-corpus-rights.md)
- **Serving proposal** — Start with an authenticated Vercel Preview on the existing Node.js 24 runtime. Port the online retrieval and generation subset against Python parity fixtures. Use a restricted Supabase role and shared transactional admission, provider budgets and a kill switch. Keep the Python ingestion and evaluation pipeline and the deployed static dashboard. [Feasibility and controls](docs/phase-6.3a-live-serving.md)
- **Release gates** — Require verified provider rights, corpus allowlisting, parity, quotas and Preview access controls before live research use. Evaluate anonymous access separately. Keep a recorded synthetic option available if research serving is blocked.

## ADR-019 — Account-free portfolio playground

- **Status** — Accepted for product scope. Phase 6.3C is complete after the protected Preview smoke run and credential cleanup. The run verified live retrieval, citation resolution, abstention and corpus isolation. Hybrid's formula transcription error is a known generation limitation. The database switch is disabled. The five ACL editions are approved for local passage review only. Python remains the authoritative offline reference.
- **Decision** — Target one public query route, no application accounts, a single approved corpus, a restricted PostgreSQL role and one shared atomic request budget with an owner kill switch. Verify on a protected Preview with Vercel Authentication. Use the existing Supabase, Gemini and Vercel services and the platform IP rate-limit rule.
- **Phase 6.3C** — The implemented route is limited to the generated Vercel Preview URL and requires both an explicit deployment flag and the database kill switch. It binds the approved manifest and exact serving counts in PostgreSQL. Preview protection and the available WAF rule are owner-managed. Public serving requires a later reviewed code change and provider eligibility. [Owner Preview runbook](docs/phase-6.3b-portfolio-mvp.md#phase-63c-protected-preview)
- **Corpus checkpoint** — The original notes are approved for local preparation. Their preview uses the existing section-aware chunk and artifact format, with a 200-word maximum and 35-word overlap for consecutive windows within each section. A separate, pinned owner authorization records storage, Gemini processing and attributed excerpts independently. Production replay verifies the reviewed source and normalized hashes and the original authorization before rebuilding the approved bundle. The loader continues to reject the unresolved draft and applies the existing corpus rights checks. [Owner authorization](corpora/veriscope-technical-notes/owner-authorization.json) Pursue external papers separately. [Source manifest](corpora/veriscope-technical-notes/source-manifest.json) · [Portfolio MVP and critical path](docs/phase-6.3b-portfolio-mvp.md)
