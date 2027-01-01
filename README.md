# VeriScope
Research paper RAG system with hybrid retrieval, grounded citations, automated evaluation, and comparative retrieval experiments.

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
