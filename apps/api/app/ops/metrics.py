from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class RequestSample:
    timestamp: float
    path: str
    status_code: int
    duration_ms: float


class MetricsCollector:
    """Bounded process-local request metrics for the single-worker MVP."""

    def __init__(self, max_samples: int = 10_000) -> None:
        self._samples: deque[RequestSample] = deque(maxlen=max_samples)
        self._lock = threading.Lock()

    def record(self, path: str, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self._samples.append(
                RequestSample(time.time(), path, status_code, duration_ms)
            )

    def snapshot(self, window_seconds: int = 3600) -> dict[str, object]:
        cutoff = time.time() - window_seconds
        with self._lock:
            samples = [sample for sample in self._samples if sample.timestamp >= cutoff]
        durations = sorted(sample.duration_ms for sample in samples)
        errors = sum(sample.status_code >= 400 for sample in samples)
        return {
            "window_seconds": window_seconds,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "requests": len(samples),
            "errors": errors,
            "error_rate": (errors / len(samples)) if samples else 0.0,
            "latency_ms": {
                "p50": _percentile(durations, 0.50),
                "p95": _percentile(durations, 0.95),
                "max": durations[-1] if durations else 0.0,
            },
            "quality": {
                "ocr_failure_rate": None,
                "citation_hit_rate": None,
                "refusal_rate": None,
                "estimated_cost": None,
                "status": "no_quality_samples",
            },
            "routes": _route_summary(samples),
        }


def _percentile(values: list[float], quantile: float) -> float:
    if not values:
        return 0.0
    index = min(len(values) - 1, max(0, round((len(values) - 1) * quantile)))
    return round(values[index], 2)


def _route_summary(samples: list[RequestSample]) -> list[dict[str, object]]:
    grouped: dict[str, list[RequestSample]] = {}
    for sample in samples:
        grouped.setdefault(sample.path, []).append(sample)
    result = []
    for path, route_samples in sorted(grouped.items()):
        result.append(
            {
                "path": path,
                "requests": len(route_samples),
                "errors": sum(item.status_code >= 400 for item in route_samples),
                "p95_ms": _percentile(
                    sorted(item.duration_ms for item in route_samples), 0.95
                ),
            }
        )
    return result
