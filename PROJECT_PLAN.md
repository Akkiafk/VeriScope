# VeriScope project plan

## Objective

Build a public, account-free retrieval-augmented generation (RAG) playground and reproducible evaluation dashboard for a SWE, MLE and AI Engineer portfolio. Use a small authorized corpus, verify on a short owner Preview, and enable public preset questions only after rights, free-tier eligibility and serving checks.

Target January 2, 2027. Prioritize a functioning live demo and the existing evaluation dashboard.

## MVP scope

- Start with the six owner-approved original technical notes. Their offline production replay and bounded production load passed. The Supabase corpus contains six documents, 32 passages and 32 verified embeddings. Clearly label the corpus in the playground. Five ACL proceedings editions are approved for local passage review only. QASPER remains a separate, blocked corpus.
- Implement baseline dense retrieval, BM25, and hybrid retrieval with Reciprocal Rank Fusion (RRF).
- Generate grounded Gemini answers with citations and supporting passages. Abstain when evidence is insufficient.
- Automate retrieval and generation evaluation separately. Compare configurations using reproducible, measured results on held-out data.
- Let eligible visitors select a predefined question without creating an account, choose Dense, BM25 or Hybrid RRF, inspect citations and evidence, see retrieval and generation latency, and open the existing evaluation dashboard.

## Non-goals

- Self-hosted large models or an always-running application backend.
- User accounts, paid services, additional infrastructure and multi-tenant operations for the portfolio MVP.
- Expansion beyond the initial corpus, model fine-tuning, or optimization before baseline measurement.

## Proposed architecture and stack

The repository, local tools, and Gemini Developer API access from the local Python diagnostic have been verified. The owner-run Supabase diagnostic verified TLS through the session pooler, 768-dimensional pgvector storage and cosine ranking, and transaction rollback. The owner confirmed the public VeriScope deployment on Vercel Hobby and an authenticated production smoke check on Node.js v24.24.0 covering Gemini embedding, Gemini generation, and Supabase PostgreSQL with pgvector. The owner also confirmed production diagnostic retirement.

| Area | Proposed implementation |
| --- | --- |
| Repository | One repository with `apps/web/` for the web app and `pipeline/` for offline work. |
| Offline processing | Python for corpus ingestion, chunking, embedding, indexing, experiments, and evaluation. |
| Online application | Next.js App Router, TypeScript, and Tailwind CSS in `apps/web/`, targeting Node.js 24.x. Phase 6.3C implements one same-origin Node.js route for an owner-protected Preview. Account-free public access requires separate eligibility and approval. The public evaluation dashboard uses static artifacts. |
| Persistence and retrieval | Supabase PostgreSQL for document and passage metadata and exact pgvector dense search. The Node adapter scores BM25 on the fixed corpus and fuses ranked lists with RRF. |
| Models | Initially use Gemini Embedding 2 (`gemini-embedding-2`) at 768 dimensions and Gemini 3.5 Flash-Lite (`gemini-3.5-flash-lite`). An owner-run production smoke check confirmed access. Evaluate model quality during subsequent phases. |
| Evaluation dashboard | Recharts visualizes measured evaluation artifacts. Run experiments offline. |
| Testing and deployment | Pytest, web build and runtime checks, GitHub Actions CI, and Vercel deployment. Codex is the primary implementation agent. |

## Roadmap and acceptance criteria

| Phase | Milestone | Acceptance criteria |
| --- | --- | --- |
| 0 | Project foundation | Repository and Codex setup recorded. Foundation documentation passes human review. |
| 1 | Minimal connected Vercel deployment | A minimal app runs at a Vercel URL. Its deployed server runtime completes bounded smoke checks against Supabase PostgreSQL with pgvector and the intended Gemini embedding and generation APIs. Verify model access, embedding dimensions, runtime compatibility, and applicable quotas. Keep credentials server-side and restrict quota-consuming smoke checks. Record observed results and outstanding limits before starting the RAG pipeline. |
| 2 | QASPER ingestion and corpus storage | Verify distribution terms and paper-level rights before creating production artifacts or using external services. Record dataset version and split policy. Ingest a reproducible corpus with attributable paper and passage IDs. |
| 3 | Offline retrieval | Implement dense, BM25, and hybrid RRF retrieval over a corpus-scoped candidate set. Verify all three strategies with synthetic fixtures. |
| 4 | Grounded answer generation | Add an offline Python interface and CLI that retrieve evidence and generate citation-validated answers. Verify all strategies, insufficient evidence, and prompt injection with bounded synthetic live checks. |
| 5 | Automated evaluation framework | Deliver an offline runner, separate retrieval and generation metrics, explicit coverage and stable JSON exports. Verify against authorized synthetic fixtures. Run a research comparison when a rights-cleared corpus is available. |
| 6.2 | Product foundation and evaluation dashboard | Deliver the shared site shell and a credential-free dashboard using independently validated static synthetic run artifacts. Verify accessibility, metrics, artifact publication, and deployment. |
| 6.3A | Research corpus rights and serving feasibility | Verify candidate rights evidence and serving constraints, document a minimal architecture, and request owner approval. |
| 6.3B | Portfolio corpus | Approve, dry-run, load and audit the original notes and their embeddings on the target project. |
| 6.3C | Minimal live RAG API (complete) | Restricted access, shared quotas and Python parity passed local verification. The owner accepted the protected live smoke run and completed credential cleanup. |
| 6.3D | Interactive Playground UI (complete) | The same-origin query form supports Dense, BM25 and Hybrid RRF. Desktop and mobile Chrome checks with mocked responses verified answers, abstention, linked evidence, timings, token usage and error states. The owner approved the design and verified desktop rendering, strategy and example selection, and the disabled-serving message in an authenticated Preview. Public inference retains its separate eligibility and approval gate. |
| 6.3 fallback | Recorded synthetic playground | If live serving remains blocked, the public dashboard remains available. A separately reviewed synthetic recording can demonstrate the product flow. |
| 7.1 | Final regression and release readiness (complete) | Local regression and release checks passed. The owner verified GitHub and Vercel settings, the intended rollback target, and the disabled Supabase serving switch. The mentor approved closure. [Audit and owner evidence](PROGRESS.md#phase-71--final-regression-and-release-readiness-complete) |
| 7 | Public deployment and project documentation (pending) | Revalidate the release SHA and deploy to Production with serving disabled under separate authorization. Verify public navigation, health, disabled endpoints, and rollback availability. Publish the README and release handoff. |
| 7.2B | Protected Preview browser verification (complete) | The owner verified live browser answers for Dense, BM25, and Hybrid RRF, an insufficient-evidence response, inline citation navigation, and shutdown. [Browser smoke results](PROGRESS.md#phase-72b--protected-preview-browser-verification-complete) |
| 7.4A/B | Public inference readiness and eligibility | The owner confirmed the provider account checks. The assessment found a conditional path for a small adult professional portfolio demo, subject to provider audience and submission requirements. |
| 7.4C | Default-disabled public inference safeguards (complete) | Offline verification and independent review approved the India-only route, declarations, screening, privacy policy, and passage attribution. The approved closeout includes mandatory Production disarming, WAF HTTP 429 verification instructions, and IP-based eligibility wording. Provider eligibility and Production activation remain open. [Verification and approval](PROGRESS.md#phase-74c--default-disabled-public-inference-safeguards-complete) |
| 7.4D | Preset-only public smoke and rollout (pending) | Deploy the reviewed preset-only release with inference disabled under separate authorization. Resolve audience eligibility and quota, verify deployed geography and WAF controls with the database switch off, and confirm rollback. A separately approved capped smoke window precedes any public launch. [Serving runbook](docs/phase-6.3b-portfolio-mvp.md#phase-74c-public-serving-runbook) |

Phase 1.3 is complete. The owner verified production connectivity and diagnostic retirement, and the offline repository cleanup checks passed. The Phase 2.1 offline QASPER ingestion implementation is complete, independently reviewed, and accepted by the owner. Production corpus clearance remains blocked on source and provider rights, with zero papers cleared in the 30-candidate sample. Overall Phase 2 remains incomplete. Database and retrieval development can proceed independently using synthetic or explicitly authorized integration fixtures. Production indexing requires a rights-cleared corpus. Sustained quotas, cross-instance load, and public-serving safeguards remain open. [Phase 1.3 evidence](PROGRESS.md#phase-13--vercel-application-foundation-completed) · [Checkpoint 2.1 follow-up](PROGRESS.md#follow-up--local-audit-ingestion-and-rights-screening)

Checkpoints 2.2 through 2.4 are complete for storage, embedding, and offline retrieval. Dense, BM25, and hybrid RRF passed synthetic integration verification. Production corpus clearance and measured retrieval baselines remain open. [Checkpoint 2.2](PROGRESS.md#checkpoint-22--corpus-storage-verified-on-supabase) · [Checkpoint 2.3](PROGRESS.md#checkpoint-23--embedding-generation-and-persistence) · [Checkpoint 2.4](PROGRESS.md#checkpoint-24--dense-bm25-and-hybrid-retrieval)

Phase 4 completed offline and bounded synthetic live verification. Generation quality, citation support, and retrieval baselines on research papers remain evaluation work. [Phase 4 results](PROGRESS.md#phase-4--grounded-answer-generation)

Phase 5 completed the offline evaluation framework and verified the versioned result schema on live and mocked synthetic runs. The research benchmark remains blocked by corpus rights. [Phase 5 progress](PROGRESS.md#phase-5--automated-evaluation-framework)

Phase 6.2 implements the product shell and static evaluation dashboard. Phase 6.3A reviewed the ACL candidates and runtime options. Phase 6.3B narrows the live MVP to one corpus and one Next.js route. B1 produced a reproducible offline draft of six technical notes with 32 passages. The owner approved the exact notes for storage, Gemini processing and attributed public excerpts under provider terms. The source-specific replay and owner-authorized production ingestion passed. Live inference remains gated on serving verification and separate approval. [B1 verification](PROGRESS.md#phase-63b1--original-technical-notes-offline-dry-run) · [Portfolio MVP checkpoints](docs/phase-6.3b-portfolio-mvp.md) · [ACL rights review](docs/phase-6.3a-corpus-rights.md)

## Evaluation protocol

- Annotate a separate ACL research evaluation with answerable and unanswerable questions. Version the corpus, keep independent development and held-out labels in local scoring inputs, and preserve the existing synthetic run provenance.
- Preserve QASPER's official paper-level assignments and verify overlap from the released records. Use train for implementation and debugging, validation for retrieval configuration selection and tuning, and test for final measurement after configurations are fixed.
- Index paper text according to a documented corpus policy and exclude evaluation questions from the index. Supply evaluation questions as normal query inputs during evaluation. Keep held-out questions out of tuning. Keep reference answers and gold evidence annotations unavailable to the system under evaluation and use them only for scoring.
- Measure retrieval against labeled evidence independently of the generator. Report Recall@K, Precision@K, MRR@K, nDCG@K, and hit rate on a common scorable cohort. Evaluate generation with deterministic reference metrics and abstention counts. Report optional model judgments of correctness, groundedness, and citation support separately.
- Fix configurations before held-out runs. Record corpus version, split IDs, model and retrieval settings, evaluation method, sample counts, and failures. Use shared questions and comparable settings when attributing differences to a configuration change.

## Key risks

| Risk | Mitigation |
| --- | --- |
| Service access, quotas, or runtime incompatibility | Verify deployed connectivity first. Record supported runtimes, model IDs, dimensions, quotas, and observed behavior. |
| Dataset licensing, attribution, or redistribution limits | Verify terms and permissions for paper text and evaluation artifacts before public release. |
| Leakage or misleading comparisons | Audit split boundaries and prompt inputs, fix configurations, and record the scoring method and run metadata. |
| Unsupported claims or broken citations | Preserve passage provenance and verify that citations resolve and support the answer. |
| Abuse, timeouts, or quota exhaustion | Bound requests, handle upstream failures, and verify public safeguards before launch. |
| BM25 performance in a serverless runtime | Measure latency and resource use on corpus-sized inputs before choosing the serving path. |
