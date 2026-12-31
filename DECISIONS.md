# VeriScope architecture decisions

A **Proposed** entry records a design choice awaiting verification. An **Accepted** entry records a project requirement or an adopted design choice. Implementation evidence belongs in PROGRESS.md.

## ADR-001 — Monorepo layout

- **Status** — Accepted for the repository layout.
- **Context** — The web app and offline tooling share corpus, retrieval, and evaluation contracts.
- **Decision** — Keep `apps/web/` and `pipeline/` in one repository. Track small, sanitized evaluation artifacts when their terms permit redistribution.
- **Rationale** — Changes to artifact schemas and their consumers can be reviewed together.
- **Trade-offs** — Python and JavaScript need separate tooling and CI checks. Shared interfaces still need stable formats and versioning.

## ADR-002 — Serverless online serving

- **Status** — Proposed.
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

- **Status** — Proposed for the connected deployment. Local Gemini API smoke tests and the authenticated Supabase session-pooler diagnostic passed. The project owner confirmed an existing Vercel Hobby account with GitHub integration and a prior deployment. VeriScope runtime verification on Vercel is pending.
- **Context** — The MVP needs public hosting, persistent vector search, embeddings, and answer generation without operating model infrastructure.
- **Decision** — Evaluate Vercel for deployment, Supabase PostgreSQL with pgvector for storage and vector search, and Gemini APIs for embeddings and generation. Verify actual access, runtime compatibility, supported models, vector dimensions, quotas, and costs before relying on the stack.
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

- **Status** — Accepted and verified for the local diagnostic on the Supabase Free project in Mumbai (`ap-south-1`).
- **Decision** — Use PostgreSQL 17.12 with pgvector 0.8.2 in the `extensions` schema as the verified baseline. Connect through the Supabase session pooler with `sslmode=require` using pinned Psycopg 3 and its bundled libpq wheel. Read `SUPABASE_DB_URL` from the environment or a single assignment in the ignored root `.env`. Use schema-qualified pgvector operations and a single transaction with explicit rollback and connection cleanup. Report observed database versions so managed patch upgrades can be recorded.
- **Rationale** — The wheel supports the project's Python 3.13 environment without a system libpq install. The diagnostic can use PostgreSQL casts and text output for three synthetic vectors with the standard library. A single transaction keeps temporary table creation, writes, and reads on the same backend.
- **Trade-offs** — `sslmode=require` encrypts traffic and leaves server identity unverified. Hostname verification requires `verify-full` with an appropriate trust configuration. Vercel runtime connectivity remains unverified. [PostgreSQL SSL modes](https://www.postgresql.org/docs/17/libpq-ssl.html#LIBPQ-SSL-PROTECTION)

## ADR-009 — Web application foundation and Node.js target

- **Status** — Adopted for the local application foundation. Deployed verification is pending under ADR-002.
- **Decision** — Use Next.js App Router, React, TypeScript, Tailwind CSS through PostCSS, and ESLint in `apps/web/`. Pin direct dependencies and retain the npm lockfile. Select Node.js `24.x` in `package.json` to align local development with the intended Vercel runtime. Use a static landing page and a Node.js `GET /api/health` handler that returns `{"status":"ok"}` as a process-level smoke check. [Vercel Node.js versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions)
- **Rationale** — App Router serves the page and the health handler in one application. Vercel supports the selected Node.js major. ESLint 10 uses the Next.js Core Web Vitals plugin directly because some plugins bundled in `eslint-config-next` still declare ESLint 9 peer ranges. TypeScript 6.0 satisfies the `typescript-eslint` compiler support range. [Next.js ESLint configuration](https://nextjs.org/docs/app/api-reference/config/eslint), [ESLint version support](https://eslint.org/version-support/)
- **Build tool** — Use Next.js's built-in webpack mode for development and production builds. Turbopack's PostCSS worker could not bind a local socket in the verification environment. The webpack build succeeded there without an additional bundler dependency. [Next.js CLI](https://nextjs.org/docs/app/api-reference/cli/next)
- **React linting** — Apply the `eslint-plugin-react-x@5.30.10` recommended TypeScript preset to application source. It supports the automatic JSX runtime. Use `eslint-plugin-react-hooks@7.1.1` for the Rules of Hooks error and exhaustive dependencies warning, with the two equivalent React X rules disabled to avoid duplicate diagnostics. The published React X peer ranges are `*` for ESLint and TypeScript. The Hooks plugin includes `^10.0.0` in its ESLint peer range. Both installed with strict peer checking under ESLint 10.17.0 and Node.js 24.15.0. [React X metadata](https://registry.npmjs.org/eslint-plugin-react-x/5.30.10), [React Hooks metadata](https://registry.npmjs.org/eslint-plugin-react-hooks/7.1.1)
- **Trade-offs** — Vercel manages the Node.js patch version. Local checks exercise macOS on Apple Silicon. The Vercel build and runtime checks will cover the deployment environment and service connectivity.
