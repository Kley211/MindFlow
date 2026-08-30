from apps.api.app.ops.metrics import MetricsCollector


def test_metrics_snapshot_reports_errors_and_percentiles() -> None:
    collector = MetricsCollector()
    collector.record("/health", 200, 10)
    collector.record("/api/v1/projects/x/query", 502, 90)
    collector.record("/api/v1/projects/x/query", 200, 30)

    result = collector.snapshot(3600)

    assert result["requests"] == 3
    assert result["errors"] == 1
    assert result["error_rate"] == 1 / 3
    latency = result["latency_ms"]
    assert latency["p50"] == 30
    assert latency["p95"] == 90
    assert latency["max"] == 90


def test_metrics_snapshot_groups_routes() -> None:
    collector = MetricsCollector()
    collector.record("/health", 200, 5)
    collector.record("/health", 503, 15)

    routes = collector.snapshot(3600)["routes"]

    assert routes == [{"path": "/health", "requests": 2, "errors": 1, "p95_ms": 15}]


def test_empty_metrics_snapshot_is_safe() -> None:
    result = MetricsCollector().snapshot(3600)

    assert result["requests"] == 0
    assert result["errors"] == 0
    assert result["error_rate"] == 0.0
    assert result["latency_ms"] == {"p50": 0.0, "p95": 0.0, "max": 0.0}
    assert result["routes"] == []
    assert result["quality"]["status"] == "no_quality_samples"
