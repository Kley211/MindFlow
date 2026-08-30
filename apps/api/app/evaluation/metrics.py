from dataclasses import asdict, dataclass
from statistics import median

from .models import EvaluationResult, EvaluationSample


@dataclass(frozen=True)
class EvaluationMetrics:
    sample_count: int
    recall_at_k: float
    citation_hit_rate: float
    refusal_precision: float
    refusal_recall: float
    latency_p50_ms: float
    latency_p95_ms: float
    estimated_cost: float

    def as_dict(self) -> dict[str, int | float]:
        return asdict(self)


def calculate_metrics(
    samples: list[EvaluationSample], results: list[EvaluationResult], k: int
) -> EvaluationMetrics:
    by_id = {result.sample_id: result for result in results}
    if set(by_id) != {sample.id for sample in samples}:
        raise ValueError("results must contain exactly one row for every sample")
    answerable = [sample for sample in samples if not sample.expected_refusal]
    expected_refusals = {sample.id for sample in samples if sample.expected_refusal}
    predicted_refusals = {result.sample_id for result in results if result.refused}
    retrieval_hits = sum(
        sample.expected_document in by_id[sample.id].retrieved_documents[:k]
        for sample in answerable
    )
    citation_hits = 0
    for sample in answerable:
        for citation in by_id[sample.id].citations:
            if citation.get("document_filename") != sample.expected_document:
                continue
            page = citation.get("page_number")
            if not sample.expected_pages or page in sample.expected_pages:
                citation_hits += 1
                break
    true_refusals = len(expected_refusals & predicted_refusals)
    latencies = sorted(result.latency_ms for result in results)
    return EvaluationMetrics(
        sample_count=len(samples),
        recall_at_k=_ratio(retrieval_hits, len(answerable)),
        citation_hit_rate=_ratio(citation_hits, len(answerable)),
        refusal_precision=_ratio(true_refusals, len(predicted_refusals)),
        refusal_recall=_ratio(true_refusals, len(expected_refusals)),
        latency_p50_ms=median(latencies) if latencies else 0,
        latency_p95_ms=_percentile(latencies, 0.95),
        estimated_cost=round(sum(item.estimated_cost for item in results), 8),
    )


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 6) if denominator else 0.0


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    index = max(0, min(len(values) - 1, int((len(values) - 1) * percentile + 0.5)))
    return values[index]
