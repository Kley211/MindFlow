from fastapi.testclient import TestClient

from apps.api.app.config import Settings
from apps.api.app.health import DependencyStatus
from apps.api.app.main import create_app


def ok() -> DependencyStatus:
    return DependencyStatus(status="ok")


def unavailable() -> DependencyStatus:
    raise ConnectionError


def test_health_generates_and_returns_request_id():
    response = TestClient(create_app(Settings())).get("/health")
    assert response.status_code == 200
    assert response.json()["request_id"] == response.headers["X-Request-ID"]


def test_health_preserves_request_id():
    response = TestClient(create_app(Settings())).get(
        "/health", headers={"X-Request-ID": "test-request"}
    )
    assert response.json()["request_id"] == "test-request"
    assert response.headers["X-Request-ID"] == "test-request"


def test_ready_returns_200_when_required_dependencies_are_ok():
    checks = {"postgres": ok, "chroma": ok, "ocr": ok}
    response = TestClient(create_app(Settings(), checks)).get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_ready_returns_503_when_dependency_is_unavailable():
    checks = {"postgres": unavailable, "chroma": ok, "ocr": ok}
    response = TestClient(create_app(Settings(), checks)).get("/ready")
    assert response.status_code == 503
    assert response.json()["dependencies"]["postgres"] == {
        "status": "error",
        "reason": "unavailable",
    }


def test_ready_returns_503_when_check_is_not_implemented():
    response = TestClient(create_app(Settings(), {})).get("/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


def test_unhandled_error_uses_stable_error_contract():
    app = create_app(Settings(), {})

    @app.get("/failure")
    def failure():
        raise RuntimeError("sensitive details")

    response = TestClient(app, raise_server_exceptions=False).get("/failure")
    assert response.status_code == 500
    assert response.json()["error"] == {
        "code": "INTERNAL_ERROR",
        "message": "An unexpected error occurred.",
        "details": {},
    }
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
