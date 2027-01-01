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
