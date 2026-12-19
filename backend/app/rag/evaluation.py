"""Offline RAG evaluation metrics: Recall@k, MRR, citation accuracy, leakage, latency."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class EvalQueryCase:
    """Single evaluation query with expected authorized and forbidden document IDs."""

    query: str
    expected_document_ids: frozenset[uuid.UUID]
    forbidden_document_ids: frozenset[uuid.UUID] = frozenset()
    expect_fallback: bool = False


@dataclass(frozen=True, slots=True)
class EvalQueryOutcome:
    """Observed retrieval and RAG outcome for one EvalQueryCase."""

    case: EvalQueryCase
    retrieved_document_ids: list[uuid.UUID]
    cited_document_ids: list[uuid.UUID]
    is_fallback: bool
    latency_ms: float
    citations_valid: bool = True


@dataclass(frozen=True, slots=True)
class EvaluationSummary:
    """Aggregated RAG evaluation metrics across a benchmark suite."""

    total_cases: int
    k: int
    recall_at_k: float
    mrr: float
    citation_accuracy: float
    permission_leakage_rate: float
    leaked_case_count: int
    fallback_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    latencies_ms: list[float] = field(default_factory=list)


def compute_recall_at_k(
    retrieved_doc_ids: Sequence[uuid.UUID],
    expected_doc_ids: frozenset[uuid.UUID],
    k: int,
) -> float:
    """Compute fraction of expected documents present in top-k retrieved results."""
    if not expected_doc_ids:
        return 1.0 if not retrieved_doc_ids[:k] else 0.0
    top_k = set(retrieved_doc_ids[:k])
    hits = len(top_k & expected_doc_ids)
    return hits / len(expected_doc_ids)


def compute_reciprocal_rank(
    retrieved_doc_ids: Sequence[uuid.UUID],
    expected_doc_ids: frozenset[uuid.UUID],
) -> float:
    """Compute 1 / rank of the first expected document in retrieved_doc_ids."""
    if not expected_doc_ids:
        return 1.0 if not retrieved_doc_ids else 0.0
    for rank, doc_id in enumerate(retrieved_doc_ids, start=1):
        if doc_id in expected_doc_ids:
            return 1.0 / rank
    return 0.0


def _percentile(sorted_values: Sequence[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    idx = (len(sorted_values) - 1) * pct
    low = int(idx)
    high = min(low + 1, len(sorted_values) - 1)
    frac = idx - low
    return sorted_values[low] * (1.0 - frac) + sorted_values[high] * frac


def evaluate_outcomes(
    outcomes: Sequence[EvalQueryOutcome],
    *,
    k: int = 5,
) -> EvaluationSummary:
    """Compute Recall@k, MRR, citation accuracy, permission leakage, fallback, and latency."""
    if not outcomes:
        return EvaluationSummary(
            total_cases=0,
            k=k,
            recall_at_k=0.0,
            mrr=0.0,
            citation_accuracy=0.0,
            permission_leakage_rate=0.0,
            leaked_case_count=0,
            fallback_rate=0.0,
            p50_latency_ms=0.0,
            p95_latency_ms=0.0,
            latencies_ms=[],
        )

    recalls: list[float] = []
    rrs: list[float] = []
    citation_scores: list[float] = []
    leaked_cases = 0
    fallback_cases = 0
    latencies = sorted(o.latency_ms for o in outcomes)

    for outcome in outcomes:
        case = outcome.case
        recalls.append(
            compute_recall_at_k(outcome.retrieved_document_ids, case.expected_document_ids, k)
        )
        rrs.append(
            compute_reciprocal_rank(outcome.retrieved_document_ids, case.expected_document_ids)
        )

        leaked = bool(
            (set(outcome.retrieved_document_ids) & case.forbidden_document_ids)
            or (set(outcome.cited_document_ids) & case.forbidden_document_ids)
        )
        if leaked:
            leaked_cases += 1

        if outcome.is_fallback:
            fallback_cases += 1

        if case.expect_fallback:
            is_valid_fallback = outcome.is_fallback and not outcome.cited_document_ids
            citation_scores.append(1.0 if is_valid_fallback else 0.0)
        elif not outcome.cited_document_ids or not outcome.citations_valid:
            citation_scores.append(0.0)
        else:
            cited_set = set(outcome.cited_document_ids)
            valid_targets = cited_set.issubset(case.expected_document_ids)
            citation_scores.append(1.0 if valid_targets else 0.0)

    n = len(outcomes)
    return EvaluationSummary(
        total_cases=n,
        k=k,
        recall_at_k=round(sum(recalls) / n, 4),
        mrr=round(sum(rrs) / n, 4),
        citation_accuracy=round(sum(citation_scores) / n, 4),
        permission_leakage_rate=round(leaked_cases / n, 4),
        leaked_case_count=leaked_cases,
        fallback_rate=round(fallback_cases / n, 4),
        p50_latency_ms=round(_percentile(latencies, 0.50), 3),
        p95_latency_ms=round(_percentile(latencies, 0.95), 3),
        latencies_ms=list(latencies),
    )
