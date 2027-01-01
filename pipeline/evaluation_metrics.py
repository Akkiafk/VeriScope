"""Deterministic retrieval, answer and abstention metrics."""

from collections import Counter
from math import ceil, log2
from statistics import mean, median

from pipeline.corpus_retrieve import tokenize


DEFAULT_K = (1, 3, 5, 10)
ABSTENTION_LABELS = ("answerable", "unanswerable")
ANSWER_STATUSES = ("answered", "insufficient_evidence")


def retrieval_scores(ranked: list[str], relevant: set[str], ks: tuple[int, ...]) -> dict | None:
    if not relevant:
        return None
    seen, ranks = set(), []
    for rank, chunk_id in enumerate(ranked[:max(ks)], 1):
        if chunk_id in relevant and chunk_id not in seen:
            ranks.append(rank)
        seen.add(chunk_id)
    scores = {}
    for k in ks:
        hits = [rank for rank in ranks if rank <= k]
        ideal = sum(1 / log2(rank + 1) for rank in range(1, min(k, len(relevant)) + 1))
        scores[str(k)] = {
            "recall": len(hits) / len(relevant), "precision": len(hits) / k,
            "mrr": 1 / hits[0] if hits else 0.0,
            "ndcg": sum(1 / log2(rank + 1) for rank in hits) / ideal,
            "hit_rate": float(bool(hits)),
        }
    return scores


def answer_tokens(text: str) -> list[str]:
    return [token for token in tokenize(text) if token not in ("a", "an", "the")]


def score_answer(answer: str, references: tuple[str, ...]) -> dict | None:
    normalized = [tokens for ref in references if (tokens := answer_tokens(ref))]
    if not normalized:
        return None
    prediction = answer_tokens(answer)
    counts = Counter(prediction)
    return {
        "exact_match": float(any(prediction == ref for ref in normalized)),
        "token_f1": max(2 * sum((counts & Counter(ref)).values()) / (len(prediction) + len(ref)) for ref in normalized),
    }


def divide(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def abstention_scores(cases: list[tuple[str, str]]) -> dict:
    counts = Counter(cases)
    tp = counts["unanswerable", "insufficient_evidence"]
    fp = counts["answerable", "insufficient_evidence"]
    tn = counts["answerable", "answered"]
    fn = counts["unanswerable", "answered"]
    valid = tp + fp + tn + fn
    eligible = sum(label in ABSTENTION_LABELS for label, _ in cases)
    return {
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "eligible_cases": eligible, "scored_cases": valid, "execution_failures": eligible - valid,
        "excluded_answerability": len(cases) - eligible,
        "coverage": divide(valid, eligible),
        "accuracy": divide(tp + tn, valid), "precision": divide(tp, tp + fp),
        "recall": divide(tp, tp + fn), "f1": divide(2 * tp, 2 * tp + fp + fn),
        "false_abstention_rate": divide(fp, fp + tn), "unanswerable_answering_rate": divide(fn, tp + fn),
        "denominators": {
            "accuracy": valid, "precision": tp + fp, "recall": tp + fn, "f1": 2 * tp + fp + fn,
            "false_abstention_rate": fp + tn, "unanswerable_answering_rate": tp + fn,
        },
    }


def latency(values: list[float]) -> dict:
    ordered = sorted(values)
    return {
        "count": len(ordered), "mean": round(mean(ordered), 3) if ordered else None,
        "median": round(median(ordered), 3) if ordered else None,
        "p95": ordered[ceil(0.95 * len(ordered)) - 1] if ordered else None,
    }


def average(values) -> float | None:
    items = [item for item in values if item is not None]
    return mean(items) if items else None
