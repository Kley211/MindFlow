import json
from pathlib import Path

import pytest

from apps.api.app.evaluation.metrics import calculate_metrics
from apps.api.app.evaluation.models import EvaluationResult, EvaluationSample
from scripts.rag_eval import load_jsonl


def sample(identifier: str, *, refusal: bool = False) -> EvaluationSample:
    return EvaluationSample(
        schema_version="1.0",
        id=identifier,
        category="refusal" if refusal else "lookup",
        project_ref="fixture-a",
        question="question",
        expected_document=None if refusal else "source.pdf",
        expected_pages=[] if refusal else [2],
        expected_refusal=refusal,
        answer_points=[],
        provenance="desensitized",
    )


def test_schema_rejects_inconsistent_expectations() -> None:
    with pytest.raises(ValueError):
        EvaluationSample(
            schema_version="1.0",
            id="v11-001",
            category="refusal",
            project_ref="a",
            question="q",
            expected_document="source.pdf",
            expected_pages=[1],
            expected_refusal=True,
            provenance="real",
        )


def test_metrics_cover_retrieval_citation_refusal_latency_and_cost() -> None:
    samples = [sample("v11-001"), sample("v11-002", refusal=True)]
    results = [
        EvaluationResult(
            sample_id="v11-001",
            retrieved_documents=["source.pdf"],
            citations=[{"document_filename": "source.pdf", "page_number": 2}],
            refused=False,
            latency_ms=100,
            estimated_cost=0.01,
        ),
        EvaluationResult(
            sample_id="v11-002", refused=True, latency_ms=300, estimated_cost=0.02
        ),
    ]
    metrics = calculate_metrics(samples, results, 8)
    assert metrics.recall_at_k == metrics.citation_hit_rate == 1
    assert metrics.refusal_precision == metrics.refusal_recall == 1
    assert metrics.latency_p50_ms == 200
    assert metrics.latency_p95_ms == 300
    assert metrics.estimated_cost == 0.03


def test_checked_in_dataset_is_valid_and_complete() -> None:
    path = Path("evaluation/v1.1/dataset.jsonl")
    rows = load_jsonl(path, EvaluationSample)
    assert len(rows) >= 30
    assert {row.category for row in rows} == {
        "lookup",
        "multi_page",
        "ocr_noise",
        "out_of_project",
        "refusal",
        "multi_turn",
    }
    assert all(
        json.loads(line)["schema_version"] == "1.0"
        for line in path.read_text(encoding="utf-8").splitlines()
    )
