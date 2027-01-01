# VeriScope

### Retrieve. Ground. Evaluate.

An evaluation-driven Retrieval-Augmented Generation (RAG) system for exploring retrieval strategies, generating grounded answers, and analyzing RAG performance.

[Live Demo](https://veriscope-ochre.vercel.app/) · [Research Playground](https://veriscope-ochre.vercel.app/playground) · [Evaluation Dashboard](https://veriscope-ochre.vercel.app/evaluation)

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-000000?style=flat-square&logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?style=flat-square&logo=supabase&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-4285F4?style=flat-square&logo=googlegemini&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?style=flat-square&logo=vercel&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

![VeriScope Homepage](docs/screenshots/homepage.png)

---

## Overview

VeriScope is an end-to-end Retrieval-Augmented Generation (RAG) system designed to investigate how different retrieval techniques influence evidence selection, answer generation, and overall system performance.

Unlike conventional document chatbots, VeriScope focuses on both **grounded answer generation and measurable evaluation**.

It provides an interactive research playground where users can experiment with retrieval strategies, generate evidence-backed answers, inspect source citations, and explore recorded evaluation results.

The project combines information retrieval, large language models, vector databases, automated evaluation, and full-stack engineering into a deployed application.

## Key Features

- **Dense Retrieval** — Semantic search using vector embeddings and cosine similarity.
- **BM25 Retrieval** — Lexical search optimized for keyword matches and technical terminology.
- **Hybrid Retrieval** — Combines semantic and lexical rankings using Reciprocal Rank Fusion (RRF).
- **Grounded Answer Generation** — Generates answers using retrieved document passages.
- **Source Citations** — Connects generated answers to supporting evidence.
- **Research Playground** — Interactive interface for experimenting with retrieval strategies.
- **Automated Evaluation** — Independently measures retrieval effectiveness and generation quality.
- **Evaluation Dashboard** — Visualizes recorded experimental results.
- **Performance Tracking** — Displays retrieval latency, generation latency, and token consumption.
- **Controlled Public Inference** — Includes rate limiting, request validation, usage caps, and an emergency serving switch.

---

## How to Use VeriScope

### 1. Open the Research Playground

Visit the [VeriScope Playground](https://veriscope-ochre.vercel.app/playground).

Select one of the available technical questions.

### 2. Select a Retrieval Strategy

Choose how VeriScope retrieves relevant evidence from its document corpus.

| Strategy | Best suited for |
| --- | --- |
| Dense Retrieval | Semantic similarity and conceptual questions |
| BM25 | Exact keywords, identifiers, and technical terminology |
| Hybrid RRF | Combining semantic and lexical relevance |

### 3. Generate an Answer

Complete the required eligibility declarations and generate an answer.

VeriScope retrieves relevant passages, constructs an evidence-grounded prompt, and generates a response using Gemini.

![Research Playground](docs/screenshots/playground.png)

### 4. Explore Source Citations

Generated answers contain citations that reference supporting document passages.

Click on a citation to inspect its source evidence and understand how the answer was constructed.

Users can also inspect retrieval latency, generation latency, token usage, and retrieved passages.

![Source Citations](docs/screenshots/citations.png)

### 5. Explore the Evaluation Dashboard

Visit the [Evaluation Dashboard](https://veriscope-ochre.vercel.app/evaluation) to explore recorded experiments and compare retrieval and generation metrics.

![Evaluation Dashboard](docs/screenshots/evaluation.png)

---

## System Architecture

```mermaid
flowchart TD
    A[Source Documents] --> B[Document Processing and Chunking]
    B --> C[Gemini Embeddings]
    B --> D[(PostgreSQL and pgvector)]
    C --> D

    E[User Question] --> F[Next.js API]
    F --> G[Retrieval Engine]

    D --> G

    G --> H[Dense Retrieval]
    G --> I[BM25 Retrieval]

    H --> J[Hybrid RRF]
    I --> J

    H --> K[Selected Evidence]
    I --> K
    J --> K

    K --> L[Grounded Prompt Construction]
    L --> M[Gemini LLM]
    M --> N[Citation Validation]
    N --> O[Answer and Supporting Evidence]
```

VeriScope separates document ingestion, retrieval, generation, and evaluation into independent components.

This modular architecture enables individual stages to be tested, evaluated, and improved without redesigning the entire system.

## Retrieval Strategies

### Dense Retrieval

Dense retrieval represents documents and queries as numerical embeddings in a high-dimensional vector space.

VeriScope uses cosine similarity to identify passages that are semantically relevant to a query.

This approach is particularly useful when a question and its supporting evidence express similar concepts using different vocabulary.

### BM25

BM25 is a lexical retrieval algorithm that ranks documents based on term frequency, inverse document frequency, and document length normalization.

It is particularly effective for queries involving exact identifiers, domain-specific terminology, and keyword-sensitive information.

### Hybrid Retrieval

Hybrid retrieval combines the rankings produced by Dense Retrieval and BM25 using Reciprocal Rank Fusion (RRF).

The RRF score for a document is calculated as:

$$
RRF(d) = \sum_{r \in R} \frac{1}{k + rank_r(d)}
$$

Where:

- `d` represents a retrieved document or passage.
- `R` represents the collection of retrieval rankings.
- `rank_r(d)` represents the position of the document in a ranking.
- `k` is a ranking constant.

Instead of directly combining incompatible similarity scores, RRF combines relative ranking positions.

This allows VeriScope to benefit from both semantic similarity and lexical relevance.

---

## Evaluation Framework

A central objective of VeriScope is to evaluate RAG systems beyond subjective answer quality.

The evaluation pipeline separates retrieval effectiveness from generation performance, enabling independent analysis of both stages.

### Retrieval Evaluation

| Metric | Description |
| --- | --- |
| Recall@K | Measures how much relevant evidence was successfully retrieved. |
| Precision@K | Measures the proportion of retrieved passages that are relevant. |
| MRR | Measures how early the first relevant passage appears. |
| nDCG@K | Evaluates ranking quality while accounting for relevance and position. |
| Hit Rate@K | Measures whether at least one relevant passage was retrieved. |

### Generation Evaluation

The generation evaluation framework analyzes:

- Answer correctness.
- Citation quality.
- Grounding in retrieved evidence.
- Abstention behavior when sufficient evidence is unavailable.

Evaluation results distinguish between synthetic experiments and other evaluation configurations to avoid presenting unsupported performance claims.

### Production Smoke Tests

All three retrieval strategies were successfully verified against the deployed production system.

| Metric | Dense | BM25 | Hybrid RRF |
| --- | ---: | ---: | ---: |
| Retrieval latency | 1,911 ms | 1,128 ms | 2,523 ms |
| Generation latency | 3,521 ms | 921 ms | 2,849 ms |
| Combined latency | 5.43 s | 2.05 s | 5.37 s |
| Retrieved passages | 5 | 5 | 5 |
| Generation tokens | 1,252 | 1,243 | 1,346 |

> These measurements are individual production smoke tests conducted using different questions. They are not controlled comparative benchmarks and should not be interpreted as evidence that one retrieval strategy consistently outperforms another.

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| Backend | Next.js API Routes, Python |
| Database | Supabase, PostgreSQL |
| Vector Storage | pgvector |
| Embedding Model | Gemini Embedding 2 |
| Language Model | Gemini 3.5 Flash Lite |
| Retrieval | Cosine Similarity, BM25, Reciprocal Rank Fusion |
| Data Visualization | Recharts |
| Testing | Pytest, Node.js Test Runner |
| Deployment | Vercel |
| Version Control | Git, GitHub |

## Engineering Highlights

- Modular retrieval, generation, and evaluation pipelines.
- Persistent vector storage using PostgreSQL and pgvector.
- Hybrid retrieval without directly combining incompatible relevance scores.
- Evidence-grounded prompt construction and citation validation.
- Independent retrieval and generation evaluation.
- Serverless deployment without hosting large machine learning models.
- API rate limiting, usage controls, and error handling.
- Automated testing and reproducible experiment tracking.
- Deployment using free-tier infrastructure.

---

## Getting Started

### Prerequisites

- Git
- Node.js and npm
- Python
- Gemini API credentials for live inference
- Supabase project for database-backed retrieval

### Clone the Repository

```bash
git clone https://github.com/Akkiafk/VeriScope.git
cd VeriScope
```

### Run the Web Application

```bash
cd apps/web
npm ci
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

Live inference requires the appropriate Gemini API credentials, Supabase database configuration, an ingested document corpus, and serving configuration.

Never commit API keys or database credentials to version control.

### Run Web Tests

From the repository root:

```bash
cd apps/web
npm test
npm run lint
npx tsc --noEmit
```

### Create a Production Build

```bash
npm run build
```

For additional implementation details, architectural decisions, and experiment records, refer to the project documentation.

---

## Current Scope and Limitations

VeriScope v1.0 is a deployed, evaluation-oriented RAG MVP.

The current public release includes:

- Four approved technical questions.
- A corpus of six authorized technical notes.
- Three retrieval strategies.
- Live grounded answer generation.
- Synthetic evaluation datasets.
- Restricted inference for eligible adult professional users in India.
- Bounded inference quotas using free-tier infrastructure.

The full QASPER research-paper corpus and research-scale benchmark evaluation are not included in the current production release.

Public free-text submission remains deferred pending additional provider-compliance and data-handling review. Complete historical deployment inventory verification also remains outstanding.

## Roadmap

- [x] Document ingestion and chunking
- [x] Vector embeddings and persistent storage
- [x] Dense retrieval
- [x] BM25 retrieval
- [x] Hybrid retrieval using RRF
- [x] Grounded answer generation
- [x] Source citations
- [x] Automated evaluation framework
- [x] Interactive research playground
- [x] Evaluation dashboard
- [x] Public MVP deployment
- [ ] Full QASPER research-paper corpus
- [ ] Free-text question submission
- [ ] Research-scale held-out evaluation
- [ ] Advanced retrieval and reranking
- [ ] Expanded grounding and faithfulness evaluation

---

## Project Documentation

| Document | Description |
| --- | --- |
| [PROJECT_PLAN.md](PROJECT_PLAN.md) | Project objectives, implementation phases, and milestones. |
| [PROGRESS.md](PROGRESS.md) | Development progress, experiments, and verification results. |
| [DECISIONS.md](DECISIONS.md) | Architectural decisions and engineering trade-offs. |
| [AGENTS.md](AGENTS.md) | Repository conventions and development guidelines. |

## Author

**Aakash**

Engineering Student at Delhi Technological University (DTU).

Interested in Artificial Intelligence, Machine Learning, Information Retrieval, and Software Engineering.

[GitHub](https://github.com/Akkiafk)

## License

This project is licensed under the MIT License.

See the [LICENSE](LICENSE) file for details.

---

**VeriScope — Retrieve. Ground. Evaluate.**

Built to explore, understand, and evaluate Retrieval-Augmented Generation systems.