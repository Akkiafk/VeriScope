\<h1 align="center">VeriScope\</h1>

\<p align="center">
&#x20; \<strong>Retrieve. Ground. Evaluate.\</strong>
\</p>

\<p align="center">
&#x20; An evaluation-driven Retrieval-Augmented Generation system for exploring retrieval strategies, generating grounded answers, and analyzing RAG performance.
\</p>

\<p align="center">
&#x20; \<a href="[https://veriscope-ochre.vercel.app/](https://veriscope-ochre.vercel.app/)">Live Demo\</a> •
&#x20; \<a href="[https://veriscope-ochre.vercel.app/playground](https://veriscope-ochre.vercel.app/playground)">Playground\</a> •
&#x20; \<a href="[https://veriscope-ochre.vercel.app/evaluation](https://veriscope-ochre.vercel.app/evaluation)">Evaluation Dashboard\</a>
\</p>

\<p align="center">
&#x20; \<img src="[https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white](https://img.shields.io/badge/Python-3776AB?style=flat-square\&logo=python\&logoColor=white)" alt="Python">
&#x20; \<img src="[https://img.shields.io/badge/Next.js-000000?style=flat-square&logo=nextdotjs&logoColor=white](https://img.shields.io/badge/Next.js-000000?style=flat-square\&logo=nextdotjs\&logoColor=white)" alt="Next.js">
&#x20; \<img src="[https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square\&logo=typescript\&logoColor=white)" alt="TypeScript">
&#x20; \<img src="[https://img.shields.io/badge/Supabase-3FCF8E?style=flat-square&logo=supabase&logoColor=white](https://img.shields.io/badge/Supabase-3FCF8E?style=flat-square\&logo=supabase\&logoColor=white)" alt="Supabase">
&#x20; \<img src="[https://img.shields.io/badge/Gemini-4285F4?style=flat-square&logo=googlegemini&logoColor=white](https://img.shields.io/badge/Gemini-4285F4?style=flat-square\&logo=googlegemini\&logoColor=white)" alt="Gemini">
&#x20; \<img src="[https://img.shields.io/badge/Vercel-000000?style=flat-square&logo=vercel&logoColor=white](https://img.shields.io/badge/Vercel-000000?style=flat-square\&logo=vercel\&logoColor=white)" alt="Vercel">
\</p>



## Overview

VeriScope is an end-to-end Retrieval-Augmented Generation (RAG) system designed to investigate how different retrieval techniques influence evidence selection, answer generation, and overall system performance.

Unlike a conventional document chatbot, VeriScope focuses on both **answer generation and measurable evaluation**. It provides a research playground where users can experiment with different retrieval strategies, inspect retrieved evidence, and explore answers grounded in source documents.

The project combines information retrieval, large language models, vector databases, automated evaluation, and full-stack engineering into a publicly deployed application.

## Key Features

- **Multiple Retrieval Strategies** — Experiment with Dense Retrieval, BM25, and Hybrid Retrieval using Reciprocal Rank Fusion (RRF).
- **Grounded Answer Generation** — Generate answers using retrieved document passages rather than relying solely on the language model's internal knowledge.
- **Source Citations** — Trace generated answers back to their supporting evidence.
- **Research Playground** — Explore retrieval configurations through an interactive interface.
- **Automated Evaluation** — Measure retrieval effectiveness and generation quality independently.
- **Evaluation Dashboard** — Visualize and compare recorded experimental results.
- **Performance Tracking** — Inspect retrieval latency, generation latency, token consumption, and retrieved passages.
- **Controlled Public Inference** — Rate limiting, request validation, usage caps, and an emergency serving switch.

## How to Use VeriScope

### 1. Open the Playground

Visit the [live playground](https://veriscope-ochre.vercel.app/playground).

Select one of the available technical questions and choose a retrieval strategy.

### 2. Choose a Retrieval Strategy

| Strategy   | Description                                                                                |
| ---------- | ------------------------------------------------------------------------------------------ |
| Dense      | Uses semantic embeddings and cosine similarity to retrieve contextually relevant passages. |
| BM25       | Uses lexical relevance to retrieve passages based on keyword matches and term importance.  |
| Hybrid RRF | Combines semantic and lexical retrieval rankings using Reciprocal Rank Fusion.             |

### 3. Generate an Answer

Complete the eligibility declarations, where applicable, and generate an answer.

VeriScope retrieves relevant passages, constructs an evidence-grounded prompt, and generates a response using Gemini.



### 4. Inspect the Supporting Evidence

Each grounded answer includes source citations that connect the generated response to its supporting document passages.

Users can inspect the retrieved evidence and analyze the retrieval and generation performance.



### 5. Explore the Evaluation Dashboard

Visit the [evaluation dashboard](https://veriscope-ochre.vercel.app/evaluation) to explore recorded experiments and compare retrieval and generation metrics.



## System Architecture

```mermaid
flowchart TD
    A[Source Documents] --> B[Document Processing and Chunking]
    B --> C[Gemini Embeddings]
    C --> D[(PostgreSQL and pgvector)]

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

VeriScope separates document ingestion, retrieval, generation, and evaluation into distinct components, allowing individual stages to be tested and compared independently.

## Retrieval Strategies

### Dense Retrieval

Documents and queries are represented as numerical embeddings. Relevant passages are retrieved using cosine similarity between query and document embeddings.

Dense retrieval is particularly useful when questions and relevant passages express similar concepts using different vocabulary.

### BM25

BM25 is a lexical retrieval algorithm that ranks documents using term frequency, inverse document frequency, and document length normalization.

It is particularly useful for exact identifiers, technical terminology, and keyword-sensitive queries.

### Hybrid Retrieval

Hybrid retrieval combines the rankings produced by Dense Retrieval and BM25 using Reciprocal Rank Fusion.

Rather than directly combining incompatible similarity scores, RRF combines the relative ranking positions of retrieved passages.

This allows the system to benefit from both semantic similarity and lexical relevance.

## Evaluation Framework

A central objective of VeriScope is to evaluate RAG systems beyond subjective answer quality.

The evaluation pipeline separates retrieval effectiveness from generation performance.

### Retrieval Evaluation

| Metric       | Purpose                                                                |
| ------------ | ---------------------------------------------------------------------- |
| Recall\@K    | Measures how much relevant evidence was successfully retrieved.        |
| Precision\@K | Measures the proportion of retrieved passages that are relevant.       |
| MRR          | Measures how early the first relevant passage appears.                 |
| nDCG\@K      | Evaluates ranking quality while accounting for relevance and position. |
| Hit Rate\@K  | Measures whether at least one relevant passage was retrieved.          |

### Generation Evaluation

The generation evaluation framework analyzes answer correctness, citation quality, and abstention behavior when sufficient evidence is unavailable.

Recorded evaluation runs distinguish mocked experiments, live synthetic experiments, and model-judged evaluations.

### Production Smoke Tests

All three retrieval strategies were successfully verified against the deployed production system.

| Metric             |    Dense |     BM25 | Hybrid RRF |
| ------------------ | -------: | -------: | ---------: |
| Retrieval latency  | 1,911 ms | 1,128 ms |   2,523 ms |
| Generation latency | 3,521 ms |   921 ms |   2,849 ms |
| Combined latency   |   5.43 s |   2.05 s |     5.37 s |
| Retrieved passages |        5 |        5 |          5 |
| Generation tokens  |    1,252 |    1,243 |      1,346 |

> These measurements are individual production smoke tests conducted using different questions. They are not controlled benchmarks and should not be interpreted as evidence that one retrieval strategy consistently outperforms another.

## Technology Stack

| Layer           | Technology                                      |
| --------------- | ----------------------------------------------- |
| Frontend        | Next.js, React, TypeScript, Tailwind CSS        |
| Backend         | Next.js API Routes, Python                      |
| Database        | Supabase, PostgreSQL                            |
| Vector Storage  | pgvector                                        |
| Embedding Model | Gemini Embedding 2                              |
| Language Model  | Gemini 3.5 Flash Lite                           |
| Retrieval       | Cosine Similarity, BM25, Reciprocal Rank Fusion |
| Visualization   | Recharts                                        |
| Testing         | Pytest, Node.js Test Runner                     |
| Deployment      | Vercel                                          |
| Version Control | Git, GitHub                                     |

## Getting Started

Clone the repository:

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

Open `http://localhost:3000` in your browser.

Live inference requires the appropriate Gemini API credentials, Supabase database configuration, an ingested corpus, and serving configuration.

Never commit API keys or database credentials to version control.

### Run Web Tests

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

For additional architecture decisions, development progress, and implementation details, refer to the project documentation.

## Project Documentation

| Document                           | Description                                                  |
| ---------------------------------- | ------------------------------------------------------------ |
| [PROJECT_PLAN.md](PROJECT_PLAN.md) | Project objectives, implementation phases, and milestones.   |
| [PROGRESS.md](PROGRESS.md)         | Development progress, experiments, and verification results. |
| [DECISIONS.md](DECISIONS.md)       | Architectural decisions and engineering trade-offs.          |
| [AGENTS.md](AGENTS.md)             | Repository conventions and development guidelines.           |

## Current Scope and Limitations

VeriScope v1.0 is a deployed, evaluation-oriented RAG MVP.

The public release currently operates with:

- Four approved technical questions.
- A corpus of six authorized technical notes.
- Restricted public inference for eligible adult professional users in India.
- Free-tier infrastructure and bounded inference quotas.
- Synthetic evaluation datasets.

The full QASPER research-paper corpus and research-scale benchmark evaluation are not included in the current production release.

Public free-text submission remains deferred pending additional provider-compliance and data-handling review. Complete historical deployment inventory verification also remains outstanding.

## Roadmap

- Expand the corpus to research papers from QASPER.
- Introduce free-text question submission with appropriate safeguards.
- Conduct held-out research-scale retrieval and generation evaluations.
- Explore reranking and advanced retrieval techniques.
- Improve citation faithfulness and grounding evaluation.
- Expand comparative experiments across RAG configurations.

## Author

**Aakash**

Engineering Student · Delhi Technological University

Interested in Artificial Intelligence, Machine Learning, Information Retrieval, and Software Engineering.

[GitHub](https://github.com/Akkiafk)

## License

See the [LICENSE](LICENSE) file for details.

---

\<p align="center">   Built to explore, understand, and evaluate Retrieval-Augmented Generation systems. \</p>
