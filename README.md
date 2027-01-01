# VeriScope

VeriScope is a retrieval-augmented generation portfolio project with Dense, BM25, and Hybrid RRF retrieval, cited answers, and a reproducible evaluation dashboard. **The preset-only public MVP is live on commit `aaf5fd9` through deployment `9Hi1kovh5`.** The public interface exposes only four owner-reviewed technical questions. [Public website](https://veriscope-ochre.vercel.app/) · [Evaluation dashboard](https://veriscope-ochre.vercel.app/evaluation) · [Release evidence](PROGRESS.md#phase-7--scoped-preset-only-public-mvp-complete)

## Architecture

- A Next.js App Router application on Vercel serves the playground and static evaluation artifacts. The server route supports Dense, BM25, and Hybrid RRF and returns answers or abstentions, ranked evidence, source attribution, and stage timings.
- Supabase PostgreSQL and pgvector store the six authorized VeriScope technical notes, 32 passages, and 32 verified 768-dimensional embeddings. Gemini Embedding 2 handles embeddings and Gemini 3.5 Flash-Lite generates grounded answers. Python handles ingestion, indexing, and offline evaluation. [Source manifest](corpora/veriscope-technical-notes/source-manifest.json) · [Owner authorization](corpora/veriscope-technical-notes/owner-authorization.json)
- Public Production inference is limited to four reviewed technical presets for adults in India using the demo professionally. The owner-authenticated Preview retains custom questions and has completed a bounded browser smoke. Both routes share the database switch and rolling limits of 3 admitted requests per minute and 20 per 24 hours. The public edge WAF permits 2 POST requests per 60 seconds per IP and begins HTTP 429 on the third request. Free-text public submissions are not enabled. [Preview evidence](PROGRESS.md#phase-72b--protected-preview-browser-verification-complete) · [Serving runbook](docs/phase-6.3b-portfolio-mvp.md#phase-74c-public-serving-runbook)

## Measured evaluation

The held-out live-provider synthetic run used four questions on five fixture passages. Retrieval and answer-text scoring covered three questions per strategy. Abstention covered all four. The dashboard also includes a mocked test run and a separate one-question development judge run. [Measured artifacts](apps/web/evaluation/runs.v1.json) · [Evaluation protocol and results](PROGRESS.md#phase-5--automated-evaluation-framework)

| Strategy | Recall@3 | Answer token F1 | Abstention accuracy |
| --- | ---: | ---: | ---: |
| Dense | 1.000 | 0.397 | 4/4 |
| BM25 | 0.667 | 0.252 | 3/4 |
| Hybrid RRF | 1.000 | 0.402 | 4/4 |

## Limitations

- These small synthetic results describe the evaluation fixture. Quality beyond the bounded six-note live smoke and sustained public capacity remain unmeasured.
- Citation checks validate that references resolve to retrieved passages. Claim support still needs inspection. An earlier Preview answer mistranscribed a symbol in the RRF formula.
- The public MVP is limited to four approved questions and the six authorized original technical notes. The audience is restricted to adults using the demo professionally in India. Free-text public input remains deferred. QASPER is blocked on paper-level clearance and has no full public evaluation. Gemini Free Tier may use submitted prompt and response content for product improvement and machine learning development, and human reviewers may read or annotate it. Provider compliance and the completeness of the Vercel deployment inventory remain outstanding review items.

## Run locally

Use Node.js 24. The frontend and evaluation dashboard run without credentials.

```sh
cd apps/web
npm ci
npm run dev
```

[Offline development and operations guide](docs/development.md) · [Project plan](PROJECT_PLAN.md)
