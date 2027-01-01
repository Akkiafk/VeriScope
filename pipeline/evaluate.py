"""Run a bounded, corpus-scoped VeriScope evaluation and export a versioned JSON report."""

import argparse
import asyncio
from collections import Counter
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
import json
import logging
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter
from uuid import uuid4

from google import genai
from psycopg import Error, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from pipeline import evaluation_data as data
from pipeline.corpus_embed import (
    DOCUMENT_CONFIG, DOCUMENT_TEMPLATE, MODEL as EMBEDDING_MODEL, QUERY_TEMPLATE, BudgetExhausted, EmbeddingError, RequestBudget,
    connection_config, embed, open_database, read_api_key, store_embedding, verify_corpus,
)
from pipeline.corpus_persist import MAX_CHUNKS, CorpusConflict, StorageError, persist_rows, set_limits
from pipeline.corpus_retrieve import (
    ELIGIBLE, FIXTURE_SOURCE, MAX_TOP_K, PRODUCTION_SOURCE, STRATEGIES, RetrievalConfig, RetrievalError,
    elapsed, retrieve_snapshot, validate_request,
)
from pipeline.evaluation_judge import RUBRIC_VERSION, SUPPORT_SCORE, judge_answer
from pipeline.evaluation_metrics import (
    ANSWER_STATUSES, DEFAULT_K, abstention_scores, answer_tokens, average, divide, latency, retrieval_scores, score_answer,
)
from pipeline.gemini_diagnostic import GENERATION_MODELS, gemini_http_options
from pipeline.grounded_answer import (
    DEFAULT_CONTEXT_BYTES, MAX_OUTPUT_TOKENS, MODEL as GENERATION_MODEL, build_context, generate_from_context,
    validate_budget,
)
from pipeline.qasper_ingest import digest, json_bytes
from pipeline.qasper_source import QasperError
from pipeline.retrieval_verify import PASSAGES, confirm_rollback, retrieval_fixture
from pipeline.supabase_diagnostic import ConfigurationError


RESULT_SCHEMA_VERSION = 1
DEFAULT_ATTEMPTS = 30
DEFAULT_GENERATION_ATTEMPTS = 15
BUNDLED_PASSAGES = (*(row for row in PASSAGES if row[0] in {"insulation", "council", "sensor", "optics"}), (
    "logging", "Pressure logging", "The ZEPHYR-47 logs pressure readings every five seconds once calibration is complete.",
))
TOKEN_FIELDS = ("prompt_tokens", "output_tokens", "total_tokens", "thinking_tokens")


@dataclass(frozen=True)
class EvaluationConfig:
    corpus_id: str
    split: str
    strategies: tuple[str, ...] = STRATEGIES
    ks: tuple[int, ...] = DEFAULT_K
    max_questions: int | None = None
    generation: bool = False
    judge: bool = False
    context_bytes: int = DEFAULT_CONTEXT_BYTES
    retrieval: RetrievalConfig = RetrievalConfig()
    generation_model: str = GENERATION_MODEL
    request_budget: int = DEFAULT_ATTEMPTS
    embedding_budget: int = DEFAULT_ATTEMPTS
    generation_budget: int = DEFAULT_GENERATION_ATTEMPTS
    authorize_research: bool = False
    authorize_judge_references: bool = False

    @property
    def ranking(self) -> RetrievalConfig:
        depth = max(max(self.ks), self.retrieval.top_k if self.generation else 1)
        return replace(self.retrieval, top_k=depth)

    def validate(self, dataset: data.Dataset, *, synthetic: bool) -> tuple[data.Question, ...]:
        if not self.strategies or set(self.strategies) - set(STRATEGIES) or len(set(self.strategies)) != len(self.strategies):
            raise data.EvaluationDataError("Choose distinct retrieval strategies.")
        if (
            not self.ks or any(type(k) is not int or not 1 <= k <= MAX_TOP_K for k in self.ks)
            or len(set(self.ks)) != len(self.ks)
        ):
            raise data.EvaluationDataError("Choose distinct K values from 1 to 100.")
        if self.max_questions is not None and (type(self.max_questions) is not int or self.max_questions < 1):
            raise data.EvaluationDataError("Maximum questions must be a positive integer.")
        if any(type(value) is not int or not 0 <= value <= 1_000 for value in (
            self.request_budget, self.embedding_budget, self.generation_budget,
        )):
            raise data.EvaluationDataError("Each request limit must be an integer from 0 to 1000.")
        if self.judge and not self.generation:
            raise data.EvaluationDataError("Judging requires generation evaluation.")
        if self.generation_model not in GENERATION_MODELS:
            raise data.EvaluationDataError("Choose one of the configured generation models.")
        self.retrieval.validate("bm25")
        validate_budget(self.context_bytes)
        for strategy in self.strategies:
            validate_request("", self.corpus_id, strategy, self.ranking, synthetic)
        if synthetic != (dataset.metadata["kind"] == "synthetic"):
            raise data.EvaluationDataError("Run synthetic datasets only against synthetic fixtures.")
        if not synthetic and (dataset.metadata["authorization"] != "owner_reviewed" or not self.authorize_research):
            raise data.EvaluationDataError("Research scoring requires owner-reviewed data and explicit authorization.")
        if not synthetic and self.judge and not self.authorize_judge_references:
            raise data.EvaluationDataError("Research judging requires approval to send reference answers to Gemini.")
        questions = dataset.select(self.split, self.max_questions)
        if any(question.corpus_id not in (None, self.corpus_id) for question in questions):
            raise data.EvaluationDataError("A selected question belongs to a different corpus.")
        return questions


def budget_state(budget: RequestBudget) -> dict:
    return {field: getattr(budget, field) for field in ("attempts", "retries", "failed_attempts")}


def budget_delta(budget: RequestBudget, previous: dict) -> dict:
    return {key: value - previous[key] for key, value in budget_state(budget).items()}


class ProviderUsage:
    def __init__(self, config: EvaluationConfig):
        self.total = RequestBudget(config.request_budget)
        embedding = RequestBudget(config.embedding_budget, shared=self.total)
        generation = RequestBudget(config.generation_budget, shared=self.total)
        self.budgets = {
            "fixture_embedding": RequestBudget(config.embedding_budget, shared=embedding),
            "query_embedding": RequestBudget(config.embedding_budget, shared=embedding),
            "generation": RequestBudget(config.generation_budget, shared=generation),
            "judge": RequestBudget(config.generation_budget, shared=generation),
        }
        self.tokens = {key: [] for key in self.budgets}

    async def embed(self, stage: str, models, prompt: str) -> list[float]:
        return await embed(
            models, prompt, self.budgets[stage],
            on_tokens=lambda count: self.tokens[stage].append({"prompt_tokens": count}),
        )

    def report(self) -> dict:
        stages = {}
        for key, budget in self.budgets.items():
            usage = self.tokens[key]
            values = {field: [item[field] for item in usage if item and item.get(field) is not None] for field in TOKEN_FIELDS}
            stages[key] = {
                **budget_state(budget), "attempt_latency_ms": latency(budget.latency_ms),
                "token_usage": {
                    field: {"observed_total": sum(tokens) if tokens else None, "reported_responses": len(tokens)}
                    for field, tokens in values.items()
                },
            }
        return {
            "attempts": self.total.attempts, "retries": sum(stage["retries"] for stage in stages.values()),
            "failed_attempts": sum(stage["failed_attempts"] for stage in stages.values()), "stages": stages,
        }


def git_state() -> dict:
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(Path(__file__).resolve().parents[1]), *args], stderr=subprocess.DEVNULL, timeout=5,
        ).strip()

    try:
        return {"commit": git("rev-parse", "HEAD").decode("ascii"), "dirty": bool(git("status", "--porcelain"))}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None}


def load_snapshot(cursor, config: EvaluationConfig, dataset: data.Dataset, questions, source) -> tuple[dict, dict]:
    cursor.execute("""
        SELECT purpose, dataset_name, dataset_version, manifest_sha256, chunker_version, target_words, overlap_words
        FROM veriscope.corpora WHERE corpus_id = %s
    """, (config.corpus_id,))
    corpus = cursor.fetchone()
    if corpus is None:
        raise StorageError("The explicit corpus does not exist.")
    synthetic = dataset.metadata["kind"] == "synthetic"
    expected = "integration_fixture" if synthetic else "production_eligible"
    if corpus["purpose"] != expected:
        raise StorageError("The stored corpus purpose does not match the evaluation dataset.")
    if not synthetic and corpus["dataset_name"] == "qasper":
        if dataset.metadata["version"] != corpus["dataset_version"]:
            raise data.EvaluationDataError("The QASPER scoring and corpus versions differ.")
        cursor.execute("""
            SELECT document_id, evaluation_split FROM veriscope.documents WHERE corpus_id = %s
        """, (config.corpus_id,))
        stored_splits = {doc["document_id"]: doc["evaluation_split"] for doc in cursor.fetchall()}
        for question in questions:
            documents = {ref.document_id for ref in question.gold}
            if question.paper_id:
                documents.add(question.paper_id)
            if not documents or any(doc in stored_splits and stored_splits[doc] != question.split for doc in documents):
                raise data.EvaluationDataError("The QASPER question lacks document scope or crosses a stored split.")

    cursor.execute(sql.SQL("SELECT chunk_id, content_sha256 FROM {} {} ORDER BY chunk_id COLLATE \"C\" LIMIT %s").format(
        source, ELIGIBLE,
    ), (config.corpus_id, EMBEDDING_MODEL, Jsonb(DOCUMENT_CONFIG), MAX_CHUNKS + 1))
    eligible = cursor.fetchall()
    if len(eligible) > MAX_CHUNKS:
        raise StorageError("The eligible corpus exceeds the offline evaluation chunk limit.")
    if not eligible:
        raise StorageError("The corpus has no passages with compatible embeddings.")

    gold_documents = sorted({ref.document_id for question in questions for ref in question.gold})
    cursor.execute(sql.SQL("""
        SELECT chunk_id, document_id, text, part, section_index, paragraph_spans FROM {}
        WHERE corpus_id = %s AND document_id = ANY(%s) LIMIT %s
    """).format(source), (config.corpus_id, gold_documents, MAX_CHUNKS + 1))
    rows = cursor.fetchall()
    if len(rows) > MAX_CHUNKS:
        raise StorageError("The labeled corpus exceeds the offline evidence mapping limit.")
    grouped = {doc: [] for doc in gold_documents}
    for row in rows:
        grouped[row["document_id"]].append(row)
    corpus.update(
        id=config.corpus_id, eligible_chunks=len(eligible), eligible_content_sha256=digest(json_bytes(eligible)),
    )
    return corpus, {doc: data.index_document(passages) for doc, passages in grouped.items()}


def relevance(question: data.Question, index: dict) -> dict:
    relevant, mappings = data.map_gold(question.gold, index)
    if question.answerability != "answerable":
        status = question.answerability
    elif not mappings:
        status = "no_gold"
    elif any(item["status"] != "mapped" for item in mappings):
        status = "gold_mapping_failed"
    else:
        status = "eligible"
    return {"status": status, "relevant_chunk_ids": sorted(relevant), "mappings": mappings}


async def retrieve_case(connection, cursor, query, strategy, config, source, query_embedder, requests, gold) -> tuple[dict, list]:
    started = perf_counter()
    state = budget_state(requests)
    failure_reason = None
    try:
        # A recoverable SQL failure must not abort the shared corpus snapshot.
        with connection.transaction():
            ranking = await retrieve_snapshot(
                cursor, query, config.corpus_id, strategy, config.ranking, source, None, None,
                query_embedder=query_embedder,
            )
    except EmbeddingError as error:
        ranking, status = None, "provider_error"
        if isinstance(error, BudgetExhausted):
            failure_reason = "request_budget_exhausted"
    except (Error, RetrievalError):
        ranking, status = None, "retrieval_error"
    else:
        status = "retrieved"
    matches = ranking["matches"] if ranking else []
    return {
        "status": status, "failure_reason": failure_reason, "latency_ms": elapsed(started),
        "stage_latency_ms": ranking["latency_ms"] if ranking else None,
        "requests": budget_delta(requests, state),
        "matches": [{key: row[key] for key in ("chunk_id", "document_id", "rank", "score", "dense_rank", "bm25_rank")
                     if key in row} for row in matches],
        "metrics": retrieval_scores([row["chunk_id"] for row in matches], set(gold["relevant_chunk_ids"]), config.ks)
        if status == "retrieved" and gold["status"] == "eligible" else None,
    }, matches


async def generate_case(question, matches, config: EvaluationConfig, models, usage: ProviderUsage) -> dict:
    started = perf_counter()
    evidence, context = build_context(matches[:config.retrieval.top_k], config.context_bytes)
    gen_budget, judge_budget = usage.budgets["generation"], usage.budgets["judge"]
    gen_before, judge_before = budget_state(gen_budget), budget_state(judge_budget)
    generated = await generate_from_context(
        question.question, evidence, context, models=models, budget=gen_budget, model=config.generation_model,
    )
    spent = budget_delta(gen_budget, gen_before)
    answer_latency = elapsed(started)
    token_counts = asdict(generated.usage) if generated.usage is not None else None
    if token_counts is not None:
        usage.tokens["generation"].append(token_counts)
    references = tuple(ref for ref in question.references if answer_tokens(ref)) if question.answerability == "answerable" else ()
    scored = score_answer(" ".join(claim.text for claim in generated.claims), references) if generated.status in ANSWER_STATUSES else None
    judge = await judge_answer(
        question.question, generated, evidence, references, enabled=config.judge, models=models,
        model=config.generation_model, budget=judge_budget,
    )
    usage.tokens["judge"].extend(result["token_usage"] for result in judge.values() if result["token_usage"] is not None)
    if generated.status == "answered":
        citation_status = "valid"
    elif generated.missing_citations or generated.invalid_citations:
        citation_status = "reference_error"
    else:
        citation_status = "not_applicable" if generated.status == "insufficient_evidence" else "unavailable"
    return {
        "status": generated.status, "failure_reason": generated.failure_reason,
        "latency_ms": answer_latency, "provider_latency_ms": generated.latency_ms,
        "token_usage": token_counts, "requests": spent, "judge_requests": budget_delta(judge_budget, judge_before),
        "answer_metrics": scored, "reference_eligible": bool(references),
        "context": [{"label": item.label, "chunk_id": item.chunk_id} for item in context.values()],
        "citations": {
            "reference_status": citation_status,
            "missing_claims": generated.missing_citations, "invalid_claims": generated.invalid_citations,
            "chunk_ids": [item.chunk_id for item in generated.citations],
        },
        "judge": judge,
    }


async def evaluate_snapshot(connection, cursor, config, dataset, questions, source, models, usage, report):
    corpus, index = load_snapshot(cursor, config, dataset, questions, source)
    report["corpus"] = corpus
    # Successes and failures are shared for the same query. No strategy retries a
    # failed shared embedding independently or submits its gold data.
    query_vectors = {}

    async def query_embedder(prompt):
        if prompt not in query_vectors:
            try:
                query_vectors[prompt] = await usage.embed("query_embedding", models, prompt)
            except EmbeddingError as error:
                query_vectors[prompt] = error
        vector = query_vectors[prompt]
        if isinstance(vector, EmbeddingError):
            raise vector
        return vector

    for question in questions:
        gold = relevance(question, index)
        case = {
            "id": question.id, "paper_id": question.paper_id, "answerability": question.answerability,
            "gold": gold, "strategies": {},
        }
        report["questions"].append(case)
        # Execute all retrieval arms before generation can consume the shared
        # budget for this question.
        matches_by_strategy = {}
        for strategy in config.strategies:
            requests = usage.budgets["query_embedding"]
            calls = requests.attempts
            retrieval, matches = await retrieve_case(
                connection, cursor, question.question, strategy, config, source, query_embedder, requests, gold,
            )
            embedding_ms = (retrieval["stage_latency_ms"] or {}).get("query_embedding_ms")
            retrieval["query_embedding_reused"] = embedding_ms is not None and requests.attempts == calls
            matches_by_strategy[strategy] = matches
            case["strategies"][strategy] = {"retrieval": retrieval, "generation": None}
        if config.generation:
            for strategy in config.strategies:
                arm = case["strategies"][strategy]
                if arm["retrieval"]["status"] != "retrieved":
                    arm["generation"] = {"status": "retrieval_failed", "reference_eligible": bool(
                        question.answerability == "answerable" and any(answer_tokens(ref) for ref in question.references)
                    )}
                else:
                    arm["generation"] = await generate_case(
                        question, matches_by_strategy[strategy], config, models, usage,
                    )


def summarize_generation(cases: list[tuple[str, dict]]) -> dict:
    outcomes = [row for _, row in cases]
    answer_metrics = [row["answer_metrics"] for row in outcomes if row.get("answer_metrics") is not None]
    scored_references = sum(row["reference_eligible"] for row in outcomes)
    attempted_judging = [row["judge"] for row in outcomes if "judge" in row]
    correctness = [judge["correctness"]["value"] for judge in attempted_judging]
    support = [judge["support"]["value"] for judge in attempted_judging if judge["support"]["value"] is not None]
    claims = [claim for verdicts in support for claim in verdicts]
    citation_rows = [row["citations"] for row in outcomes if "citations" in row]
    return {
        "statuses": dict(Counter(row["status"] for row in outcomes)),
        "answer_metrics": {
            "eligible_cases": scored_references, "scored_cases": len(answer_metrics),
            "coverage": divide(len(answer_metrics), scored_references),
            **{key: average(row[key] for row in answer_metrics) for key in ("exact_match", "token_f1")},
        },
        "abstention": abstention_scores([(label, row["status"]) for label, row in cases]),
        "citation_references": {
            "statuses": dict(Counter(row["reference_status"] for row in citation_rows)),
            **{key: sum(values) if (values := [row[key] for row in citation_rows if row[key] is not None]) else None
               for key in ("missing_claims", "invalid_claims")},
        },
        "judge": {
            "correctness": average(correctness),
            "groundedness": average(average(SUPPORT_SCORE[claim["groundedness"]] for claim in row) for row in support),
            "citation_support": average(average(SUPPORT_SCORE[claim["citation_support"]] for claim in row) for row in support),
            "scored_claims": len(claims), "scored_support_cases": len(support),
            "scored_correctness_cases": sum(value is not None for value in correctness),
            "unsupported_claims": sum(claim["groundedness"] == "unsupported" for claim in claims) if claims else None,
            "partially_supported_claims": sum(claim["groundedness"] == "partial" for claim in claims) if claims else None,
            "statuses": {
                task: dict(Counter(judge[task]["status"] for judge in attempted_judging))
                for task in ("correctness", "support")
            },
        },
        "answer_latency_ms": latency([row["latency_ms"] for row in outcomes if "latency_ms" in row]),
        "judge_latency_ms": latency([
            result["latency_ms"] for judge in attempted_judging for result in judge.values()
            if result["latency_ms"] is not None
        ]),
    }


def summarize(questions: list[dict], config: EvaluationConfig) -> dict:
    eligible = [case for case in questions if case["gold"]["status"] == "eligible"]
    common = [
        case for case in eligible if all(
            case["strategies"][strategy]["retrieval"]["metrics"] is not None for strategy in config.strategies
        )
    ]
    common_ids = {case["id"] for case in common}
    summary = {
        "coverage": {
            "selected_cases": len(questions), "mapped_retrieval_cases": len(eligible),
            "common_scored_cases": len(common), "common_retrieval_coverage": divide(len(common), len(eligible)),
            "excluded_retrieval_cases": {case["id"]: case["gold"]["status"] for case in questions
                                         if case["gold"]["status"] != "eligible"},
            "excluded_comparison_cases": [case["id"] for case in eligible if case["id"] not in common_ids],
        },
        "strategies": {},
    }
    for strategy in config.strategies:
        arms = [case["strategies"][strategy] for case in questions]
        rankings = [arm["retrieval"] for arm in arms]
        comparison = [case["strategies"][strategy]["retrieval"]["metrics"] for case in common]
        summary["strategies"][strategy] = {
            "retrieval": {
                "statuses": dict(Counter(row["status"] for row in rankings)),
                "scored_cases": sum(row["metrics"] is not None for row in rankings),
                "latency_ms": latency([row["latency_ms"] for row in rankings]),
                "successful_latency_ms": latency([row["latency_ms"] for row in rankings if row["status"] == "retrieved"]),
                "macro": {
                    str(k): {name: average(scores[str(k)][name] for scores in comparison)
                             for name in ("recall", "precision", "mrr", "ndcg", "hit_rate")}
                    for k in sorted(config.ks)
                },
            },
            "generation": summarize_generation([
                (case["answerability"], arm["generation"]) for case, arm in zip(questions, arms, strict=True)
            ]) if config.generation else None,
        }
    return summary


def failed_cases(questions: list[dict]) -> bool:
    for case in questions:
        for arm in case["strategies"].values():
            generation = arm["generation"] or {}
            if arm["retrieval"]["status"] != "retrieved" or (
                generation and generation["status"] not in ANSWER_STATUSES
            ) or any(result["status"] in ("provider_error", "validation_error", "claim_limit")
                     for result in generation.get("judge", {}).values()):
                return True
    return False


async def run_evaluation(connection, dataset: data.Dataset, config: EvaluationConfig, *, models, provider_mode: str) -> dict:
    """Evaluate on an idle owner connection or a disposable integration database.

    The caller supplies the Gemini models interface and explicitly identifies
    whether it is a live client or a test double.
    """
    if provider_mode not in ("live", "mocked"):
        raise data.EvaluationDataError("Specify a live or mocked provider.")
    synthetic = dataset.metadata["kind"] == "synthetic"
    questions = config.validate(dataset, synthetic=synthetic)
    if synthetic and provider_mode == "live" and config.request_budget > DEFAULT_ATTEMPTS:
        raise data.EvaluationDataError("The live synthetic fixture is capped at 30 total attempts.")
    usage = ProviderUsage(config)
    started = perf_counter()
    report = {
        "schema_version": RESULT_SCHEMA_VERSION, "run_id": str(uuid4()), "timestamp_utc": datetime.now(UTC).isoformat(),
        "git": git_state(), "status": "running", "provider_mode": provider_mode,
        "dataset": {
            **dataset.metadata, "sha256": dataset.sha256, "split": config.split, "max_questions": config.max_questions,
            "selected_question_ids": [question.id for question in questions],
        },
        "corpus": None, "fixture": None,
        "configuration": {
            "strategies": config.strategies, "ks": tuple(sorted(config.ks)), "retrieval": asdict(config.ranking),
            "embedding": {
                "model": EMBEDDING_MODEL, "configuration": DOCUMENT_CONFIG, "query_template": QUERY_TEMPLATE,
            },
            "generation": {
                "enabled": config.generation, "model": config.generation_model, "context_bytes": config.context_bytes,
                "retrieval_depth": config.retrieval.top_k, "max_output_tokens": MAX_OUTPUT_TOKENS, "temperature": 0,
            },
            "judge": {
                "enabled": config.judge, "model": config.generation_model, "rubric_version": RUBRIC_VERSION,
                "reference_processing_authorized": synthetic or config.authorize_judge_references,
            },
            "provider_attempt_limits": {
                "total": config.request_budget, "embeddings": config.embedding_budget,
                "generation_and_judge": config.generation_budget,
            },
        },
        "questions": [],
    }
    fixture_inserted = False
    if synthetic:
        report["fixture"] = {"production_view_rows": None, "rollback_confirmed": False}
    phase = "setup"
    try:
        with connection.transaction(force_rollback=synthetic), connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ " + ("READ WRITE" if synthetic else "READ ONLY"))
            set_limits(cursor)
            source = PRODUCTION_SOURCE
            if synthetic:
                source = FIXTURE_SOURCE
                fixture = retrieval_fixture(config.corpus_id, BUNDLED_PASSAGES)
                report["fixture"]["counts"] = fixture.counts
                with connection.cursor() as writes:
                    if persist_rows(writes, fixture) != "inserted":
                        raise StorageError("Choose a fresh synthetic corpus ID.")
                    fixture_inserted = True
                    verify_corpus(writes, fixture)
                    writes.execute("SELECT count(*) FROM veriscope.production_chunks WHERE corpus_id = %s", (config.corpus_id,))
                    report["fixture"]["production_view_rows"] = writes.fetchone()[0]
                    if report["fixture"]["production_view_rows"] != 0:
                        raise StorageError("A synthetic fixture appeared in the production view.")
                    titles = {row[1]: row[4] for row in fixture.documents}
                    phase = "fixture_embedding"
                    for chunk in fixture.chunks:
                        prompt = DOCUMENT_TEMPLATE.format(title=titles[chunk[2]], content=chunk[4])
                        vector = await usage.embed("fixture_embedding", models, prompt)
                        store_embedding(writes, config.corpus_id, chunk[1], vector)
            phase = "evaluation"
            await evaluate_snapshot(connection, cursor, config, dataset, questions, source, models, usage, report)
            report["status"] = "completed_with_failures" if failed_cases(report["questions"]) else "completed"
    except BudgetExhausted:
        report.update(status="failed", failure_stage=phase, failure_reason="request_budget_exhausted")
    except (CorpusConflict, StorageError, data.EvaluationDataError, EmbeddingError, Error):
        report.update(status="failed", failure_stage=phase)
        # Partial records are useful diagnostics. Use only fully processed cases in the aggregates.
    finally:
        if fixture_inserted:
            try:
                confirm_rollback(connection, config.corpus_id)
            except (StorageError, Error):
                report.update(status="failed", failure_stage="rollback_verification")
            else:
                report["fixture"]["rollback_confirmed"] = True
    complete = [
        case for case in report["questions"] if all(
            strategy in case["strategies"] and (not config.generation or case["strategies"][strategy]["generation"] is not None)
            for strategy in config.strategies
        )
    ]
    report["aggregate"] = summarize(complete, config)
    report["aggregate"]["coverage"].update(
        expected_cases=len(questions), selected_cases=len(questions), completed_cases=len(complete),
    )
    report["provider"] = usage.report()
    report["runtime_ms"] = elapsed(started)
    return report


def export_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            json.dump(report, output, indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True)
            output.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


async def run_cli(args, config, dataset) -> dict:
    synthetic = dataset.metadata["kind"] == "synthetic"
    config.validate(dataset, synthetic=synthetic)
    if synthetic and config.request_budget > DEFAULT_ATTEMPTS:
        raise data.EvaluationDataError("The live synthetic fixture is capped at 30 total attempts.")
    uses_provider = synthetic or config.generation or any(strategy != "bm25" for strategy in config.strategies)
    key = read_api_key() if uses_provider else None
    with open_database(connection_config(args.project_ref)) as connection:
        if key is None:
            return await run_evaluation(connection, dataset, config, models=None, provider_mode="live")
        with genai.Client(api_key=key, vertexai=False, http_options=gemini_http_options()) as client:
            async with client.aio as async_client:
                return await run_evaluation(connection, dataset, config, models=async_client.models, provider_mode="live")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, help="Local scoring dataset. Omit for the bundled synthetic fixture.")
    parser.add_argument("--qasper-jsonl", action="store_true", help="Read the existing local QASPER scoring export.")
    parser.add_argument("--split", choices=data.SPLITS, required=True)
    parser.add_argument("--project-ref", required=True)
    parser.add_argument("--corpus-id", required=True)
    parser.add_argument("--strategies", choices=STRATEGIES, nargs="+", default=STRATEGIES)
    parser.add_argument("--k", dest="ks", type=int, nargs="+", default=DEFAULT_K)
    parser.add_argument("--generation", action="store_true")
    parser.add_argument("--judge", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-questions", type=int)
    parser.add_argument("--request-budget", type=int, default=DEFAULT_ATTEMPTS)
    parser.add_argument("--embedding-budget", type=int, default=DEFAULT_ATTEMPTS)
    parser.add_argument("--generation-budget", type=int, default=DEFAULT_GENERATION_ATTEMPTS)
    parser.add_argument("--generation-model", choices=GENERATION_MODELS, default=GENERATION_MODEL)
    parser.add_argument("--context-bytes", type=int, default=DEFAULT_CONTEXT_BYTES)
    parser.add_argument("--generation-top-k", type=int, default=RetrievalConfig.top_k)
    parser.add_argument("--candidate-depth", type=int)
    parser.add_argument("--k1", type=float, default=RetrievalConfig.k1)
    parser.add_argument("--b", type=float, default=RetrievalConfig.b)
    parser.add_argument("--rrf-k", type=int, default=RetrievalConfig.rrf_k)
    parser.add_argument("--authorize-research", action="store_true")
    parser.add_argument("--authorize-judge-references", action="store_true")
    args = parser.parse_args(argv)
    if args.qasper_jsonl and not args.dataset:
        parser.error("--qasper-jsonl requires --dataset.")
    if args.dataset and args.dataset.resolve() == args.output.resolve():
        parser.error("The result output must differ from the scoring input.")
    candidate_depth = args.candidate_depth if args.candidate_depth is not None else max(
        RetrievalConfig.candidate_depth, max(args.ks), args.generation_top_k if args.generation else 1,
    )
    config = EvaluationConfig(
        corpus_id=args.corpus_id, split=args.split, strategies=tuple(args.strategies), ks=tuple(args.ks),
        max_questions=args.max_questions, generation=args.generation, judge=args.judge, context_bytes=args.context_bytes,
        retrieval=RetrievalConfig(args.generation_top_k, args.k1, args.b, candidate_depth, args.rrf_k),
        generation_model=args.generation_model, request_budget=args.request_budget, embedding_budget=args.embedding_budget,
        generation_budget=args.generation_budget, authorize_research=args.authorize_research,
        authorize_judge_references=args.authorize_judge_references,
    )
    try:
        dataset = data.load_dataset(args.dataset, qasper_jsonl=args.qasper_jsonl, reviewed=args.authorize_research)
        report = asyncio.run(run_cli(args, config, dataset))
        export_report(args.output, report)
    except (ConfigurationError, data.EvaluationDataError, EmbeddingError, RetrievalError, QasperError) as error:
        print(json.dumps({"status": "request_error", "detail": str(error)}), file=sys.stderr)
        return 1
    except Exception:
        print(json.dumps({"status": "setup_error", "detail": "Check dataset, output, database and provider configuration."}),
              file=sys.stderr)
        return 1
    print(json.dumps({"status": report["status"], "run_id": report["run_id"], "output": str(args.output)}))
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(main())
