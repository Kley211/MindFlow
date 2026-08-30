from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from .metrics import MetricsCollector

router = APIRouter(prefix="/api/v1/ops")


def get_metrics(request: Request) -> MetricsCollector:
    collector = getattr(request.app.state, "metrics_collector", None)
    if collector is None:
        raise RuntimeError("metrics collector is not configured")
    return collector


MetricsDependency = Annotated[MetricsCollector, Depends(get_metrics)]


@router.get("/metrics")
async def metrics(
    collector: MetricsDependency,
    window_seconds: int = Query(default=3600, ge=60, le=86400),
) -> dict[str, object]:
    return collector.snapshot(window_seconds)
