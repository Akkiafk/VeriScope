# VeriScope
Research-oriented retrieval-augmented generation with dense, BM25, and hybrid RRF retrieval, grounded citations, and reproducible evaluation. The public frontend shows recorded synthetic experiments. QASPER corpus clearance and live public queries remain pending.

Run the credential-free product frontend locally with Node.js 24.

```sh
cd apps/web
npm ci
npm run dev
```

The home page links to the evaluation dashboard and the playground availability page. Evaluation is statically rendered from reviewed artifacts. Python owns ingestion, retrieval, generation, and evaluation.

## Live portfolio playground

The target is a public, account-free playground with Dense, BM25 and Hybrid RRF retrieval, live Gemini answers and abstention, linked evidence, and retrieval and generation timings. The first corpus is the original VeriScope technical notes. The owner has approved the reviewed versions for three scoped uses. The approved corpus is stored and indexed in Supabase. Public inference remains gated. Five ACL editions are approved for local passage review only. The dashboard displays the existing synthetic evaluation results. [Portfolio MVP checkpoints](docs/phase-6.3b-portfolio-mvp.md) · [ACL corpus rights review](docs/phase-6.3a-corpus-rights.md)

Phase 6.3C adds `POST /api/rag` for a protected owner Preview. Send JSON with `question` and a `strategy` of `dense`, `bm25`, or `hybrid`. The response includes the ranked source passages, citation labels and chunk IDs, separate stage times, and token counts when reported. Both deployment and database gates start disabled. [Protected Preview runbook](docs/phase-6.3b-portfolio-mvp.md#phase-63c-protected-preview)

## Original technical notes dry run

The proposed launch corpus contains six original VeriScope technical notes. The [source manifest](corpora/veriscope-technical-notes/source-manifest.json) binds each document ID and version to the original Markdown and normalized source hashes. The source manifest preserves the original review input. The [separate owner authorization](corpora/veriscope-technical-notes/owner-authorization.json) records the approved uses for those exact versions. This corpus contains no evaluation questions or gold evidence labels.

Run the offline preview from the repository root with the project Python environment.

```sh
.venv/bin/python -m pipeline.notes_ingest \
  --source-manifest corpora/veriscope-technical-notes/source-manifest.json \
  --output data/processed/veriscope-technical-notes-v1-draft
```

The offline tool uses the existing section-aware chunker and writes the familiar `manifest.json`, `rights.json`, and `retrieval/chunks.jsonl` layout to the ignored output directory. An identical rerun can reuse the output. If inputs change, use an updated manifest and a new output directory. The draft is rejected by the database loader under the existing production and fixture purposes. Review the [recorded counts](PROGRESS.md#phase-63b1--original-technical-notes-offline-dry-run).

### Approved notes replay

The owner authorization is scoped to the exact version 1.0.0 source manifest and the six document hashes it binds. The production loader reconstructs the entire approved bundle and compares it byte for byte. The notes use the existing production rights flags and corpus isolation, with attribution and links to the exact reviewed source commit. Neither a copied or rehashed artifact bundle nor approval attached to another source corpus can satisfy this replay.

The following commands operate offline.

```sh
notes=corpora/veriscope-technical-notes
bundle=data/processed/veriscope-technical-notes-v1-approved

.venv/bin/python -m pipeline.notes_ingest \
  --source-manifest "$notes/source-manifest.json" \
  --authorization "$notes/owner-authorization.json" --output "$bundle"
.venv/bin/python -m pipeline.corpus_persist load --dry-run \
  --input "$bundle" --corpus-id veriscope-technical-notes-v1 \
  --purpose production_eligible --cache "$notes" --rights "$notes/owner-authorization.json"
```

Expect one corpus, six documents and 32 passages. The verified approved bundle manifest SHA-256 is `ff1aa0858da31c8b0c528ed0f24a83605b5e495bfcd0825045c5f2796b80623d`.

### Bounded notes load and embedding

Run the following block from the repository root **only after separate authorization for production ingestion** and confirmation of the account-specific prerequisites.

- `SUPABASE_DB_URL` is the owner session-pooler URI for the intended project, with `sslmode=verify-full`. `PGSSLROOTCERT` points to the project's dashboard CA file. Confirm the corpus migration exists on that project.
- `VERISCOPE_SUPABASE_PROJECT_REF` is the intended dashboard project reference. `GEMINI_API_KEY` is from the intended Gemini project with current Free access to `gemini-embedding-2`. `SUPABASE_DB_URL` and `GEMINI_API_KEY` may come from the ignored root `.env`. Other variables must be set in the shell environment. Keep credentials out of shell arguments, logs and committed files.
- Confirm the key's RPM, TPM and RPD headroom for up to 40 attempts and approximately 13,000 input tokens with retry headroom. Quotas are shared at project level. Use one process and avoid concurrent jobs for the same provider project. Confirm terms eligibility for the operator, execution region and intended account. [Gemini rate limits](https://aistudio.google.com/docs/rate-limits) · [Available regions](https://aistudio.google.com/docs/available-regions)

```sh
(
  set -eu
  unset PGHOSTADDR PGSERVICE
  : "${VERISCOPE_SUPABASE_PROJECT_REF:?Set the dashboard project reference}"

  notes=corpora/veriscope-technical-notes
  bundle=data/processed/veriscope-technical-notes-v1-approved

  .venv/bin/python -c 'import os; from pipeline.corpus_embed import connection_config, read_api_key; connection_config(os.environ["VERISCOPE_SUPABASE_PROJECT_REF"]); read_api_key()'
  .venv/bin/python -m pipeline.corpus_persist load \
    --input "$bundle" --corpus-id veriscope-technical-notes-v1 \
    --purpose production_eligible --cache "$notes" --rights "$notes/owner-authorization.json"
  .venv/bin/python -m pipeline.corpus_embed --project-ref "$VERISCOPE_SUPABASE_PROJECT_REF" embed \
    --input "$bundle" --corpus-id veriscope-technical-notes-v1 \
    --cache "$notes" --rights "$notes/owner-authorization.json" \
    --request-budget 40 --min-request-interval-ms 3000
  .venv/bin/python -m pipeline.corpus_embed --project-ref "$VERISCOPE_SUPABASE_PROJECT_REF" embed --dry-run \
    --input "$bundle" --corpus-id veriscope-technical-notes-v1 \
    --cache "$notes" --rights "$notes/owner-authorization.json"
)
```

Expect `inserted` on a fresh load or `unchanged` on an identical rerun. A fresh index should need 32 embedding attempts before retries. The total cap is 40 attempts, with at least three seconds between starts, including retries. The command embeds one passage at a time with 768 dimensions. It sends zero query embeddings and zero generation requests. The final read-only dry run must report `valid: 32`, `missing: 0`, `stale: 0`, `stored: 0` and `api_requests: 0`. It checks the stored rows, model, dimensions, embedding settings and passage hashes through the same replay path. If the index run stops early, the valid vectors are resumable. Inspect the remaining state and seek approval for any additional attempt budget before rerunning live.

The owner approved each use subject to applicable terms. Google requires authority for its submission grant and its unpaid service may use inputs and outputs for product improvement and human review. Use non-sensitive text, an adult eligible operator, and an available region for professional or business purposes. Unpaid live access for users in the EEA, Switzerland or the UK is outside this release plan under the current terms. Supabase requires necessary rights for service processing and its customer-data and aggregated-data grants. Account terms and actual quotas must be confirmed before execution. Public serving has its own release gate. [Google submission terms](https://developers.google.com/terms#b_submission_of_content) · [Gemini unpaid terms](https://aistudio.google.com/docs/terms) · [Supabase terms](https://supabase.com/terms)

## QASPER source and attribution

The candidate corpus is QASPER v0.3.0 from the Allen Institute for AI. Cite Pradeep Dasigi, Kyle Lo, Iz Beltagy, Arman Cohan, Noah A. Smith, and Matt Gardner, “A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers,” NAACL 2021. Ai2 lists QASPER under CC BY 4.0. Preserve supplied notices and indicate changes when sharing material covered by that license. [Dataset card](https://huggingface.co/datasets/allenai/qasper) · [Paper and citation](https://aclanthology.org/2021.naacl-main.365/) · [CC BY 4.0 terms](https://creativecommons.org/licenses/by/4.0/legalcode.en)

The archive and ingestion checks run locally. Public corpus generation requires paper-level clearance, and the initial review cleared zero of 30 candidates. [Checkpoint 2.1 findings](PROGRESS.md#follow-up--local-audit-ingestion-and-rights-screening)

## Local QASPER audit and ingestion

From the repository root, cache the two version-pinned archives in `data/raw/qasper-v0.3/`. Reuse the cache for subsequent audits. The audit verifies the publisher's SHA-256 values and reads the expected JSON members directly from the archives. It reports aggregate split statistics and a deterministic shortlist for rights review. [Pinned archive links and checksums](PROGRESS.md#release-and-schema)

```sh
mkdir -p data/raw/qasper-v0.3
curl -q --fail --silent --show-error --location --max-time 60 --proto '=https' \
  --output data/raw/qasper-v0.3/qasper-train-dev-v0.3.tgz \
  'https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-train-dev-v0.3.tgz?versionId=PVl1ofaATXMYFgEb.9Rei3dJqZ4XzhBg' \
  --output data/raw/qasper-v0.3/qasper-test-and-evaluator-v0.3.tgz \
  'https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-test-and-evaluator-v0.3.tgz?versionId=MWliK0rgHeKzeNbQ_AmemEkriliL7eHF'
.venv/bin/python -m pipeline.qasper_ingest audit --candidates 10
.venv/bin/python -m pytest -q pipeline/tests/test_qasper_ingest.py
```

Use a reviewed JSON file with `schema_version` equal to `1`, `dataset_version` equal to `"0.3.0"`, `archives_sha256` from the audit report, and a `papers` list. Each entry identifies its `paper_id`, official `split` (`train`, `dev`, or `test`), and `status`. Use `unresolved` or `excluded` with a `reason` until clearance is verified.

A `cleared` entry requires the audit's exact `title` and `source_sha256`, an `authors` list, `source_version` such as a versioned arXiv ID, the corresponding `source_url`, and `verified_on` in `YYYY-MM-DD` form. Use a canonical `license_url` for `license_id` equal to `CC-BY-4.0`, `CC-BY-3.0` (Unported), or `CC0-1.0`. Record `license_evidence`, `source_match_evidence`, `third_party_review`, `provider_rights_evidence`, and `attribution` as review notes. The build validates this record against the source and allowlist. The reviewer verifies the underlying evidence.

The reviewer sets `approved_uses` to `{"public_excerpts": true, "gemini_processing": true, "supabase_storage": true}` only after confirming all three uses for the proposed launch scope. Use owner-reviewed manifests as build inputs.

```sh
.venv/bin/python -m pipeline.qasper_ingest build \
  --rights data/raw/qasper-v0.3/rights-review.json \
  --output data/processed/qasper-v0.3-reviewed \
  --per-split 10 --target-words 400 --overlap-words 60
```

A successful build writes `retrieval/chunks.jsonl`, a selected `rights.json` summary, and `manifest.json`. The corpus manifest records selected IDs, file hashes, byte counts, and word-length statistics. Chunk spans use zero-based original paragraph indices and half-open character offsets. Use a new output directory for a changed build. Identical reruns can reuse an existing output.

For local scoring, pass `--evaluation-output data/processed/qasper-v0.3-scoring` to write the selected questions and answer annotations to a separate directory. Keep that directory and the original rights review manifest local. Use only the question as the evaluation query. Keep benchmark answers and evidence in scoring.

## Corpus storage

The private PostgreSQL `veriscope` schema stores corpus releases in `corpora`, source metadata and clearance in `documents`, and ordered passages and source spans in `chunks`. The document key is `(corpus_id, document_id)` and the passage key is `(corpus_id, chunk_id)`. Source IDs and chunk IDs can recur across corpus releases. The loader preserves the original IDs and records a separate SHA-256 of each passage's UTF-8 text. Questions, answers, gold evidence, and the owner’s rights evidence notes stay local.

`chunks.embedding` is nullable `extensions.vector(768)`. A stored vector requires a model identifier, a nonempty JSON configuration, a nonzero norm, and the content hash of the embedded passage. A future dense query must explicitly match the intended model and configuration and rank ascending by pgvector cosine distance (`OPERATOR(extensions.<=>)`). This schema uses ordinary primary-key and uniqueness indexes. [pgvector search and operators](https://github.com/pgvector/pgvector/tree/v0.8.2)

### Validate a corpus offline

Generate and validate the original three-passage synthetic fixture from the repository root.

```sh
.venv/bin/python -m pipeline.corpus_persist fixture --output data/processed/corpus-fixture
.venv/bin/python -m pipeline.corpus_persist load \
  --input data/processed/corpus-fixture --corpus-id fixture-checkpoint-22 \
  --purpose integration_fixture --dry-run
.venv/bin/python -m pytest -q
```

The `fixture-` identifier prefix is reserved for integration fixtures. This loader accepts only the built-in synthetic source in fixture mode. For eligible QASPER material, it verifies the manifest's hashes and sizes, rebuilds the complete normalized bundle against the pinned local archives and the original owner-reviewed clearance manifest, and compares the outputs byte for byte. An edited bundle with recomputed hashes, an exported rights summary supplied in place of the original review, and a scoring export all fail validation. Eligibility requires approval for public excerpts, Gemini processing, and Supabase storage. QASPER clearance remains blocked. Once an owner has cleared a corpus, the offline validation command is

```sh
.venv/bin/python -m pipeline.corpus_persist load \
  --input data/processed/qasper-v0.3-reviewed --corpus-id qasper-v0-3-reviewed-v1 \
  --purpose production_eligible --cache data/raw/qasper-v0.3 \
  --rights data/raw/qasper-v0.3/rights-review.json --dry-run
```

After the owner approves a load on the target database, omit `--dry-run` to persist it. The loader uses the session-pooler TLS connection from `SUPABASE_DB_URL` in the environment or the ignored root `.env`. It validates up to 20,000 chunks and 32 MiB of chunk JSONL before connecting, caps each manifest and rights input at 4 MiB, then writes in batches of 200 in one transaction. PostgreSQL limits lock waits to 5 seconds, statements to 15 seconds, and the transaction to 120 seconds. Identical reruns compare stored immutable fields and report unchanged rows, including after embeddings are added. Use a new corpus ID for a changed artifact or owner-review file. A conflict reports the scopes and record counts it could compare. A validation rejection reports one rejected bundle. The loader only inserts records.

### Owner-run Supabase migration and verification

Checkpoint 2.2 is already applied and verified on the intended VeriScope Supabase project. The commands below describe the initial application to an approved target. [Checkpoint 2.2 results](PROGRESS.md#checkpoint-22--corpus-storage-verified-on-supabase)

Review the SQL and verifier, copy the intended project's reference and session-pooler settings from its dashboard, and keep `veriscope` out of the Data API's exposed schemas. The owner commands check that the URI uses the shared session pooler on port 5432, the `postgres` database, and the `postgres.<project-ref>` username for the specified project. Run `inspect` from the repository root and confirm `corpus_schema_exists` is `false` before applying. Run `verify` after `apply` succeeds. Owner approval is required for `apply` and `verify`. [Custom schema exposure](https://supabase.com/docs/guides/api/using-custom-schemas)

```sh
VERISCOPE_PROJECT_REF='project-reference-from-the-dashboard'
env -u SUPABASE_DB_URL .venv/bin/python -m pipeline.corpus_database inspect --project-ref "$VERISCOPE_PROJECT_REF"
env -u SUPABASE_DB_URL .venv/bin/python -m pipeline.corpus_database apply --project-ref "$VERISCOPE_PROJECT_REF"
env -u SUPABASE_DB_URL .venv/bin/python -m pipeline.corpus_database verify --project-ref "$VERISCOPE_PROJECT_REF"
```

`env -u SUPABASE_DB_URL` removes the inherited URI for that process so Python reads the ignored root `.env`. It leaves the parent shell and other settings intact. Omit it when intentionally using an exported URI. The owner commands reject `PGHOSTADDR` and `PGSERVICE` because either can override libpq's destination address. The migration creates the private schema and applies the versioned SQL in one transaction. It refuses an existing `veriscope` schema. Record the applied SQL filename and sanitized verifier output. Future migrations should add a new ordered SQL file.

The verifier uses a unique synthetic corpus ID and checks table definitions, effective grants, RLS, foreign keys, uniqueness, 768-dimensional vectors, idempotency, conflicts, fixture exclusion, and exact cosine distances of `0, 1, 2`. It rolls back the fixture transaction and checks that the generated ID is absent from all three tables in a separate read-only transaction. The local database probe also exercised durable commits across connections. The live verifier requires only the database connection.

RLS is enabled on the three tables with no access policies. The migration revokes schema and relation privileges from `PUBLIC`, `anon`, `authenticated`, and `service_role`. Owner credentials are for offline operations. Owners and roles with `BYPASSRLS` bypass RLS, so privileged credentials themselves remain sensitive. Future public retrieval should use a separately provisioned server-side role with access only to `veriscope.production_chunks` and an explicit serving corpus ID. The view requires production purpose and affirmative clearance for all three uses, so stored fixtures are excluded. [PostgreSQL row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html)

For owner operations, use `verify-full` on the session pooler. Download the CA certificate from the intended project's **Database Settings → SSL Configuration**. Keep the dashboard pooler DNS hostname in the URI and set its `sslmode` query parameter to `verify-full` in the ignored root `.env`. The verified local setup keeps the CA at `~/.config/veriscope/supabase-ca.crt`. Set `PGSSLROOTCERT` in the owner shell with `export PGSSLROOTCERT="$HOME/.config/veriscope/supabase-ca.crt"`. Run the read-only `inspect` command first to verify that the configured connection succeeds. [Supabase session-pooler certificate guidance](https://supabase.com/docs/guides/database/psql) · [PostgreSQL trust configuration](https://www.postgresql.org/docs/17/libpq-ssl.html#LIBPQ-SSL-CLIENT)

## Embedding generation

From the repository root, use the verified Supabase owner setup above and the dedicated project's `GEMINI_API_KEY` in the environment or ignored root `.env`. The embedding command requires `sslmode=verify-full` and `PGSSLROOTCERT` set to the dashboard CA.

For an already stored built-in fixture, inspect the work first and then run the embedding command.

```sh
.venv/bin/python -m pipeline.corpus_embed --project-ref "$VERISCOPE_PROJECT_REF" \
  embed --corpus-id fixture-checkpoint-22 --synthetic-fixture --dry-run
.venv/bin/python -m pipeline.corpus_embed --project-ref "$VERISCOPE_PROJECT_REF" \
  embed --corpus-id fixture-checkpoint-22 --synthetic-fixture --request-budget 10
```

Once a production corpus has cleared review and been stored, use its corpus ID and the same `--input`, `--cache`, and original `--rights` inputs used for the load. The replay verifies the stored corpus and clearance. The request sends the verified title and passage text.

Dry run reads the database and reports valid, stale, and missing vectors. It makes zero Gemini calls and needs only database access. The default budget is 20 requests per run, configurable from 1 to 100. Each attempt counts as one request and one input. Each chunk gets at most three attempts with a 20-second deadline per request. The command backs off on transient errors and stops when Gemini requires a wait longer than 15 seconds. Run the same command again after an interruption or budget exhaustion to resume from committed vectors. Check remaining Gemini project quota before allocating a run budget. [Gemini rate limits](https://aistudio.google.com/docs/rate-limits)

The owner-only live verifier creates a fresh three-passage synthetic corpus, commits and rereads its embeddings, verifies a zero-request rerun, and runs one synthetic cosine query. It shares a hard cap of 20 requests and inputs across indexing, retries, and the query. It checks that the production view excludes the fixture and confirms cleanup of that unique corpus. Only run it with authorization for provider calls and fixture writes. [Live results](PROGRESS.md#checkpoint-23--embedding-generation-and-persistence)

```sh
.venv/bin/python -m pipeline.corpus_embed --project-ref "$VERISCOPE_PROJECT_REF" verify
```

## Offline retrieval

Use the existing owner session-pooler configuration and dashboard CA. Choose an explicit corpus ID. The production path reads the private `veriscope.production_chunks` view. For a stored and embedded built-in fixture, use its `fixture-` corpus ID with `--synthetic-fixture` in an owner-authorized test.

```sh
.venv/bin/python -m pipeline.corpus_retrieve hybrid --project-ref "$project_ref" \
  --corpus-id fixture-example --synthetic-fixture --query "orthogonal direction" \
  --top-k 3 --candidate-depth 10 --rrf-k 60 --k1 1.5 --b 0.75
```

Select `dense`, `bm25`, or `hybrid`. Default top-k is 10 and default hybrid candidate depth is 50 per component. All strategies use the same corpus-scoped set of passages with current, compatible embeddings. BM25 scores passage text using Unicode NFKC normalization, case folding, and alphanumeric tokens. Each distinct query term contributes once. Dense and hybrid use the existing Gemini query template. BM25 uses zero Gemini requests.

The JSON response includes ranked passages, cosine similarity, BM25 or RRF scores as applicable, citation metadata, and one-based hybrid component ranks. Latencies in milliseconds cover query embedding (including retries and backoff), database search and row fetching, BM25 index construction and scoring, and RRF. Retrieval subtotal excludes DB connection, session setup, fixture identity checks, and CLI startup. A null stage means it did not run. Dense and hybrid propagate embedding failures to the caller.

The Python entry point is `pipeline.corpus_retrieve.retrieve`. Pass an idle Psycopg connection and, for dense or hybrid, the Gemini async models object and a `RequestBudget`. Retrieval uses a read-only repeatable-read transaction.

The owner-only live verifier uses six original passages, two fixed queries and a single rollback transaction. Run only with the configured project and explicit authorization. It shares a cap of 20 Gemini requests and inputs including retries.

```sh
.venv/bin/python -m pipeline.retrieval_verify --project-ref "$project_ref"
```

For the SQL-backed automated cases, apply the existing storage migration to a disposable local pgvector database. Point `VERISCOPE_TEST_PG_SOCKET` and `VERISCOPE_TEST_PG_PORT` at its private Unix socket and run `.venv/bin/python -m pytest -q pipeline/tests`. The pytest suite makes zero Gemini calls.

## Grounded answer generation

Use the owner session-pooler configuration, dashboard CA, and dedicated Gemini key described above. Supply the ID of a stored, rights-cleared and embedded corpus. Select `dense`, `bm25`, or `hybrid`.

```sh
.venv/bin/python -m pipeline.grounded_answer hybrid --project-ref "$VERISCOPE_PROJECT_REF" \
  --corpus-id "$VERISCOPE_CORPUS_ID" --question "What was the study's main finding?" \
  --top-k 10 --context-bytes 24000
```

The async Python interface is `pipeline.grounded_answer.answer(connection, question, corpus_id, strategy, models=...)`. Pass an idle Psycopg connection and the existing Gemini client's async models object, with optional `RetrievalConfig`, context budget, and per-operation request budgets. Retrieval uses the rights-filtered production view. The CLI accepts top-k from 1 to 100 and raises the default hybrid candidate depth of 50 when top-k is higher. It inherits the existing retrieval scoring defaults.

The context budget defaults to 24,000 UTF-8 bytes, configurable from 2 to 64,000. It counts the serialized evidence array, including passage labels, titles, section names, and JSON escaping. Whole passages are included in ranked order when they fit. Labels are assigned consecutively to the included passages. Gemini 3.5 Flash-Lite receives the question and evidence as JSON data with a separate system instruction, temperature zero, structured JSON output, and a 1,024-token output limit. Each claim requires a citation label, and VeriScope resolves citation metadata from the retrieved rows. The checks establish that labels refer to evidence supplied to the model. Semantic support and prompt-injection resistance require separate evaluation.

JSON reports the answer, status, resolved citations, corpus ID, strategy, latency in milliseconds, request counts including retries, and generation token usage. Missing metrics and token counts use `null`. The CLI exits successfully for `answered` and `insufficient_evidence`. It reports `retrieval_error`, `provider_error`, or `validation_error` on stderr with a nonzero exit code. Empty or fully excluded evidence skips generation. Each operation uses at most three attempts by default, with a 20-second request deadline and bounded retry waits. The total latency covers retrieval, context packing, generation and validation, excluding CLI startup and client setup.

The owner-only live verifier uses a fixed original synthetic passage. The verifier caps generation at eight requests and embeddings at six, including retries. Expect five generation requests and three embedding requests without retries. It tests all three strategies, abstention with evidence present, and one combined injection attempt in the question and passage. It verifies production-view exclusion, rolls the fixture back, and checks absence in a separate transaction. [Live results](PROGRESS.md#phase-4--grounded-answer-generation)

```sh
export PGSSLROOTCERT="$HOME/.config/veriscope/supabase-ca.crt"
.venv/bin/python -m pipeline.grounded_verify --project-ref "$VERISCOPE_PROJECT_REF"
```

## Offline evaluation

Phase 5 uses `pipeline.evaluate.run_evaluation(connection, dataset, config, models=..., provider_mode=...)` and the CLI below. Runs use one corpus-scoped, repeatable-read snapshot. Dense cosine, BM25, and hybrid RRF use the same eligible passages and the existing scoring algorithms. The default retrieval configuration is BM25 `k1=1.5` and `b=0.75`, RRF `k=60` and 50 candidates per component, and `K=1,3,5,10`. Each strategy ranks once per question at the largest required depth. Dense and hybrid share one query embedding per distinct question. Record whether embedding work was reused when comparing latency. Generation uses the first 10 ranks, a 24,000-byte evidence budget, and the existing Gemini 3.5 Flash-Lite defaults, including temperature zero and the 1,024-token output cap. A fixed configuration makes the experiment reproducible. Remote responses can vary between runs.

### Run an authorized synthetic evaluation

Set `VERISCOPE_PROJECT_REF` to the intended Supabase project reference. The runner uses the configured owner session pooler with `verify-full`, the dashboard CA and the dedicated project's Gemini key. Check remaining project quota before running. The fixture uses five original passages and a fresh `fixture-` corpus ID, verifies zero production-view rows, and checks absence after rolling back. The default is retrieval only. This command evaluates all three strategies end to end with a shared cap of 22 attempts, including retries.

```sh
export PGSSLROOTCERT="$HOME/.config/veriscope/supabase-ca.crt"
.venv/bin/python -m pipeline.evaluate \
  --project-ref "$VERISCOPE_PROJECT_REF" --corpus-id "fixture-phase5-$(date +%s)" \
  --split test --strategies dense bm25 hybrid --k 1 3 5 10 --generation \
  --request-budget 22 --embedding-budget 10 --generation-budget 12 \
  --output data/processed/evaluation/phase5-synthetic-live.json
```

For a separate judge smoke check on the development split, budget for indexing, generation and two judge calls. The example below allows up to eight attempts. Use `--max-questions` to evaluate a prefix of the selected split in question-ID order. Use `--candidate-depth`, `--k1`, `--b`, and `--rrf-k` for development experiments and freeze them before running the test split.

```sh
.venv/bin/python -m pipeline.evaluate \
  --project-ref "$VERISCOPE_PROJECT_REF" --corpus-id "fixture-phase5-judge-$(date +%s)" \
  --split dev --strategies bm25 --generation --judge \
  --request-budget 8 --embedding-budget 5 --generation-budget 3 \
  --output data/processed/evaluation/phase5-judge-live.json
```

Owner-reviewed QASPER scoring can use the existing local JSONL export with `--dataset FILE --qasper-jsonl`. Supply the matching production-eligible corpus ID and `--authorize-research` after confirming authorization and the fixed experimental configuration. Research judging also requires `--authorize-judge-references` to send references to Gemini in the correctness call. QASPER clearance remains open. The evaluator reads local files and uses an explicitly selected database corpus. [Phase 5 results](PROGRESS.md#phase-5--automated-evaluation-framework)

### Dataset contract and evidence alignment

The native JSON object uses `schema_version: 1`, stable `id`, `version` and provenance `source` identifiers, `kind` (`synthetic` or `research`), `authorization` (`original_synthetic` for synthetic, `owner_reviewed` or `unreviewed` for research), and `questions`. Each record carries a unique `id`, `split` (`train`, `dev`, or `test`), `question`, nullable `paper_id` and `corpus_id`, `answerability` (`answerable`, `unanswerable`, or `ambiguous`), a list of acceptable `references`, and a list of `gold` refs. Each ref specifies a `document_id` with either a stored `chunk_id` or an exact source `paragraph`. Unanswerable records have empty references and evidence. See the bundled [development](pipeline/evaluation_fixtures/dev.json) and [held-out](pipeline/evaluation_fixtures/test.json) examples.

The QASPER adapter reads the existing `paper_id`, `split`, and `qa` wrapper. It keeps answerable annotators' yes/no, free-form, or joined extractive answers and the union of their evidence paragraphs. Conflicting answerability annotations become `ambiguous`. The native loader rejects duplicate IDs and document overlap among loaded splits. QASPER scoring against PostgreSQL also checks selected paper assignments against the stored corpus. A split exported on its own has no other scoring files available for cross-file validation. Keep development and held-out exports separate, and use the ingestion split checks.

The evaluator reconstructs source paragraphs from stored character spans, joins the chunker's slices by offset, and matches paragraph text with NFKC and whitespace normalization within a named document. All chunks overlapping a unique match are relevant. Repeated matches inside the same document are `ambiguous`. Unmatched references, including non-text evidence, are `unmapped`. A question with any failed reference mapping is excluded from retrieval scoring and reported by ID. Alignment uses every passage in the authorized corpus snapshot, so a gold chunk with a missing eligible vector remains in the recall denominator. Only the question enters retrieval. Generation receives the question and passages retrieved and packed by the existing grounding code. Source text in retrieved passages can overlap gold evidence. The scorer's labels and references stay outside retrieval, indexing and generation.

### Metrics and coverage

- **Retrieval.** Given binary relevance, Recall@K divides the number of distinct relevant hits by the number of gold chunks. Precision@K divides hits by K, including missing ranks. MRR@K is the reciprocal of the first relevant rank or zero. nDCG@K divides the sum of `1/log2(rank + 1)` at relevant ranks by the same sum at the first `min(K, gold chunks)` ranks. Hit rate@K is one for any hit and zero otherwise. A repeated chunk counts only at its first rank and later occurrences occupy their original positions. Empty relevance is unavailable. Per-question scores use successful rankings on answerable questions whose gold refs all map. The primary macro averages weight questions equally and use the intersection of scorable questions across all selected strategies. The report counts eligible and scored questions and lists comparison exclusions.
- **Answer text.** Normalize Unicode with NFKC and case folding, tokenize alphanumeric runs, and drop English articles. Exact match compares token sequences. Token F1 uses multiset overlap and computes twice the overlap divided by the sum of prediction and reference token counts. Take the maximum of each metric independently over usable references. Successful abstentions on answerable cases score zero against usable references. Execution failures and empty normalized reference sets have unavailable scores. Abstractive paraphrases, numeric variants and different wording can score low despite equivalent meaning.
- **Abstention.** Unanswerable is the positive class. TP is an abstention on an unanswerable question, FP an abstention on an answerable question, TN an answer on an answerable question, and FN an answer on an unanswerable question. Accuracy is `(TP+TN)/(TP+TN+FP+FN)`, precision `TP/(TP+FP)`, recall `TP/(TP+FN)` and F1 `2TP/(2TP+FP+FN)`. False abstention is `FP/(FP+TN)`. Unanswerable answering rate is `FN/(TP+FN)`. Zero denominators are `null`. Confusion counts use completed answer or abstention responses, including a successful retrieval with no evidence fitting the budget. Retrieval, provider and validation failures stay outside the confusion matrix and lower reported coverage. Ambiguous answerability is excluded from label-dependent scores.
- **Judging.** The optional `veriscope-judge-v1` rubric scores correctness against acceptable references as incorrect, partial, or correct. A separate call scores each claim's groundedness against the actual packed evidence and citation support against its cited subset. These verdicts are unsupported, partial, or supported. All three use 0, 0.5 and 1 respectively. Support averages claims within each answer, then averages available answers. The export reports judge statuses, available samples, and unsupported and partially supported claim counts. A separate system instruction treats all JSON fields as untrusted data, and the scorer validates completed response types, exact fields and verdict counts. Local citation reference checks report missing or invalid references independently. Judge verdicts are model assessments and can be sensitive to wording, prompt injection, and model bias. Disabled judging leaves its scores unavailable.

### Local result JSON

The versioned result object uses `schema_version: 1`. Its top-level fields include `run_id`, `timestamp_utc`, `git`, `status`, `provider_mode`, `dataset`, `corpus`, `configuration`, `fixture`, `questions`, `aggregate`, `provider`, and `runtime_ms`. Use `dataset.kind` and `provider_mode` to distinguish synthetic or research datasets and live or mocked providers. Dataset SHA-256 hashes canonical scoring records sorted by ID. Corpus metadata includes the stored manifest digest and a separate hash of eligible passage IDs and source content hashes. Remote vector values can vary.

- Join questions by `questions[].id` and then by strategy name. Use each strategy's `retrieval.matches` for ranked passage IDs, scores, and optional hybrid component ranks. Gold mapping statuses and passage IDs are in `questions[].gold`.
- Read comparisons at `aggregate.strategies[STRATEGY].retrieval.macro["K"]`. In generation mode read the sibling `generation` object for answer metrics, abstention, citation reference counts and judge results. A retrieval-only arm has a null generation result. A generation arm skipped after a retrieval failure carries `status: "retrieval_failed"` and its scoring eligibility. Use coverage and statuses alongside scores.
- Latencies use milliseconds. A latency summary gives count, mean, median and nearest-rank p95. Retrieval and generation timings omit CLI startup. Generation timing includes context packing and response validation and excludes judging. The report includes per-attempt latency and actual attempts, retries and failed attempts per provider stage. Token fields give observed totals and counts of reporting responses. Tokens from responses without usage remain unavailable. Fixture indexing and judging both count toward provider limits.
- A run is `completed`, `completed_with_failures`, or `failed`. The latter provides `failure_stage` where available. The CLI writes the result atomically and exits nonzero for failures. Null metrics remain unavailable, including on empty samples. The report stores IDs, metadata and scores, with question text, reference answers, evidence text, generated prose and credentials omitted. Review dataset and corpus identifiers before publishing research artifacts.

Reproduce the offline synthetic comparison using the disposable local PostgreSQL setup described above. The provider is mocked and the fixture is rolled back.

```sh
VERISCOPE_EVALUATION_TEST_OUTPUT=data/processed/evaluation/phase5-synthetic-mocked.json \
  .venv/bin/python -m pytest -q pipeline/tests/test_evaluation.py -k end_to_end_three_strategies
```

### Publish synthetic results to the dashboard

The three Phase 5 source exports stay under the ignored `data/processed/evaluation/` directory. Keep their original run IDs and use the exact exports recorded in [Phase 5 progress](PROGRESS.md#phase-5--automated-evaluation-framework). The publishing command reads those three files, checks their provider modes, splits, and judge configuration, and regenerates [runs.v1.json](apps/web/evaluation/runs.v1.json) without contacting a provider or a database.

```sh
npm --prefix apps/web run publish:evaluation
npm --prefix apps/web test
git diff -- apps/web/evaluation/runs.v1.json
```

Before committing a publication, review the input authorization, run identities and modes, and the resulting diff. The shared [schema-v1 contract](apps/web/evaluation/contract.ts) allowlists public metadata, Git provenance, configuration, dataset and corpus fingerprints, aggregate measurements, provider counts, and runtime. It drops the complete question-level tree, selected question IDs, exclusion identifiers, internal corpus IDs, fixture details, and other unlisted fields. The strict runtime decoder rejects unexpected fields, unknown schema versions, unsupported strategy and K combinations, malformed values, and inconsistent score or coverage counts. Use a reviewed contract revision for new dataset types or metadata.

The web tests compare retained metrics and configuration against the original exports when they are present. Clean checkouts can validate the committed projections independently. The dashboard labels missing values as **Unavailable** and preserves measured zeros. It shows each run separately with coverage and exact-value tables alongside the interactive retrieval chart. Recorded mock latencies describe test execution. The current artifacts include a live-provider synthetic test, a live-provider synthetic development judge run, and a mocked synthetic test. Research benchmark results and the recorded synthetic playground remain future work.
