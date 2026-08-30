import argparse
import json
import sys
import time
from pathlib import Path
from urllib import error, request

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.api.app.evaluation.metrics import calculate_metrics
from apps.api.app.evaluation.models import EvaluationResult, EvaluationSample


def load_jsonl(path: Path, model):
    rows = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue
        try:
            rows.append(model.model_validate_json(line))
        except Exception as exc:
            raise ValueError(f"{path}:{line_number}: {exc}") from exc
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate or score MindFlow RAG evaluation JSONL."
    )
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--results", type=Path)
    parser.add_argument("--base-url")
    parser.add_argument("--project-map", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--top-k", type=int, default=8)
    args = parser.parse_args()
    samples = load_jsonl(args.dataset, EvaluationSample)
    categories = {sample.category for sample in samples}
    if len(samples) < 30 or len(categories) != 6:
        raise SystemExit(
            "dataset must contain at least 30 samples across all six categories"
        )
    payload: dict[str, object] = {
        "dataset": str(args.dataset),
        "schema_version": "1.0",
        "sample_count": len(samples),
        "categories": sorted(categories),
    }
    results_path = args.results
    if args.base_url:
        if not args.project_map:
            raise SystemExit("--project-map is required with --base-url")
        project_map = json.loads(args.project_map.read_text(encoding="utf-8"))
        generated = run_rag(samples, args.base_url, project_map)
        results_path = (
            args.output.with_suffix(".results.jsonl")
            if args.output
            else Path("artifacts/rag-eval-results.jsonl")
        )
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(
            "\n".join(item.model_dump_json() for item in generated) + "\n",
            encoding="utf-8",
        )
    if results_path:
        results = load_jsonl(results_path, EvaluationResult)
        payload["metrics"] = calculate_metrics(samples, results, args.top_k).as_dict()
        payload["results"] = str(results_path)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def run_rag(
    samples: list[EvaluationSample], base_url: str, project_map: dict[str, str]
) -> list[EvaluationResult]:
    results: list[EvaluationResult] = []
    for sample in samples:
        project_id = project_map.get(sample.project_ref)
        if not project_id:
            raise ValueError(f"missing project mapping for {sample.project_ref}")
        question = "\n".join([*sample.prior_turns, sample.question])
        payload = json.dumps(
            {"question": question, "answer_mode": "knowledge_base"}
        ).encode("utf-8")
        started = time.perf_counter()
        try:
            response = request.urlopen(
                request.Request(
                    f"{base_url.rstrip('/')}/api/v1/projects/{project_id}/query",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                ),
                timeout=180,
            )
            body = json.loads(response.read())
        except (error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"RAG request failed for {sample.id}: {exc}") from exc
        telemetry = body.get("telemetry") or {}
        results.append(
            EvaluationResult(
                sample_id=sample.id,
                retrieved_documents=telemetry.get("retrieved_documents") or [],
                citations=body.get("citations") or [],
                refused=body.get("retrieval_status") == "insufficient",
                latency_ms=(time.perf_counter() - started) * 1000,
                estimated_cost=float(telemetry.get("estimated_cost") or 0),
            )
        )
    return results


if __name__ == "__main__":
    main()
