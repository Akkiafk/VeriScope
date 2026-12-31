# VeriScope architecture decisions

A **Proposed** entry records a design choice awaiting verification. An **Accepted** entry records a project requirement. Implementation evidence belongs in PROGRESS.md.

## ADR-001 — Monorepo layout

- **Status** — Proposed.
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

- **Status** — Proposed, with service access and compatibility pending.
- **Context** — The MVP needs public hosting, persistent vector search, embeddings, and answer generation without operating model infrastructure.
- **Decision** — Evaluate Vercel for deployment, Supabase PostgreSQL with pgvector for storage and vector search, and Gemini APIs for embeddings and generation. Verify actual access, runtime compatibility, supported models, vector dimensions, quotas, and costs before relying on the stack.
- **Rationale** — Managed services cover the proposed deployment and retrieval needs with a small operational footprint.
- **Trade-offs** — Provider limits and model availability can constrain corpus size and public traffic. Embedding model changes may require reindexing. Paid infrastructure requires explicit approval.
