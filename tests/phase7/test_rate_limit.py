from fastapi.testclient import TestClient

from apps.api.app.config import Settings
from apps.api.app.main import create_app
from apps.api.app.ops.rate_limit import SlidingWindowRateLimiter
from apps.api.app.rag.errors import RagError, RagErrorCode


def test_sliding_window_limiter_returns_retry_after_and_recovers() -> None:
    now = 100.0
    limiter = SlidingWindowRateLimiter(lambda: now)

    assert limiter.check("query:user-1", 2, 60).allowed
    assert limiter.check("query:user-1", 2, 60).allowed
    rejected = limiter.check("query:user-1", 2, 60)
    assert not rejected.allowed
    assert rejected.retry_after_seconds == 60

    now = 161.0
    assert limiter.check("query:user-1", 2, 60).allowed


def test_zero_limit_disables_limiter() -> None:
    limiter = SlidingWindowRateLimiter(lambda: 100.0)
    for _ in range(10):
        assert limiter.check("upload:user-1", 0, 60).allowed


def test_limiter_bounds_tracked_keys() -> None:
    limiter = SlidingWindowRateLimiter(lambda: 100.0, max_keys=2)

    limiter.check("query:user-1", 1, 60)
    limiter.check("query:user-2", 1, 60)
    limiter.check("query:user-3", 1, 60)

    assert limiter.check("query:user-1", 1, 60).allowed


def test_rate_limit_error_contract_includes_retry_after() -> None:
    app = create_app(Settings(), {})

    @app.get("/limited")
    def limited():
        from apps.api.app.ops.rate_limit import RateLimitError

        raise RateLimitError(17)

    response = TestClient(app, raise_server_exceptions=False).get("/limited")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "17"
    assert response.json()["error"] == {
        "code": "RATE_LIMIT_EXCEEDED",
        "message": "Too many requests. Try again later.",
        "details": {"retry_after_seconds": 17},
    }


def test_model_quota_error_contract_includes_retry_after() -> None:
    app = create_app(Settings(), {})

    @app.get("/model-quota")
    def model_quota():
        raise RagError(
            RagErrorCode.MODEL_QUOTA_EXCEEDED,
            "The daily model call quota has been reached.",
            retry_after_seconds=123,
        )

    response = TestClient(app, raise_server_exceptions=False).get("/model-quota")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "123"
    assert response.json()["error"]["code"] == "MODEL_QUOTA_EXCEEDED"
