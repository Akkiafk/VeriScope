# VeriScope

VeriScope is a retrieval-augmented generation portfolio project with Dense, BM25, and Hybrid RRF retrieval, cited answers, and a reproducible evaluation dashboard. **The public website and dashboard are live. Public inference is disabled.** The owner verified all four preset smoke cases. The free-text candidate awaits review and deployment approval. [Public website](https://veriscope-ochre.vercel.app/) · [Evaluation dashboard](https://veriscope-ochre.vercel.app/evaluation) · [Deployment evidence](PROGRESS.md#phase-74d2--production-deployment-with-public-inference-disabled-complete)

## Architecture

- A Next.js App Router application on Vercel serves the playground and static evaluation artifacts. The server route supports Dense, BM25, and Hybrid RRF and returns answers or abstentions, ranked evidence, source attribution, and stage timings.
- Supabase PostgreSQL and pgvector store the six authorized VeriScope technical notes, 32 passages, and 32 verified 768-dimensional embeddings. Gemini Embedding 2 handles embeddings and Gemini 3.5 Flash-Lite generates grounded answers. Python handles ingestion, indexing, and offline evaluation. [Source manifest](corpora/veriscope-technical-notes/source-manifest.json) · [Owner authorization](corpora/veriscope-technical-notes/owner-authorization.json)
- The candidate restores free-text questions with optional examples. Public inference remains gated for eligible adults in India using it professionally. Owner-authenticated Preview retains custom questions and has completed a bounded browser smoke. Both routes share the database switch and rolling limits of 3 admitted requests per minute and 20 per 24 hours. [Preview evidence](PROGRESS.md#phase-72b--protected-preview-browser-verification-complete) · [Serving runbook](docs/phase-6.3b-portfolio-mvp.md#phase-74c-public-serving-runbook)

## Measured evaluation

The held-out live-provider synthetic run used four questions on five fixture passages. Retrieval and answer-text scoring covered three questions per strategy. Abstention covered all four. The dashboard also includes a mocked test run and a separate one-question development judge run. [Measured artifacts](apps/web/evaluation/runs.v1.json) · [Evaluation protocol and results](PROGRESS.md#phase-5--automated-evaluation-framework)

| Strategy | Recall@3 | Answer token F1 | Abstention accuracy |
| --- | ---: | ---: | ---: |
| Dense | 1.000 | 0.397 | 4/4 |
| BM25 | 0.667 | 0.252 | 3/4 |
| Hybrid RRF | 1.000 | 0.402 | 4/4 |

## Limitations

- These small synthetic results describe the evaluation fixture. Quality beyond the bounded six-note Preview smoke and sustained Production capacity remain unmeasured.
- Citation checks validate that references resolve to retrieved passages. Claim support still needs inspection. An earlier Preview answer mistranscribed a symbol in the RRF formula.
- QASPER remains blocked on paper-level clearance. Five ACL proceedings editions are approved for local review only. Public free-text serving requires a submission-rights and unpaid-service data review. The local disclosure screen catches some obvious cases. Google may use unpaid inputs and outputs for product improvement and human review.

## Run locally

Use Node.js 24. The frontend and evaluation dashboard run without credentials.

```sh
cd apps/web
npm ci
npm run dev
```

[Offline development and operations guide](docs/development.md) · [Project plan](PROJECT_PLAN.md)
