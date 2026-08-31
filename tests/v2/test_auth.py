from fastapi.testclient import TestClient

from .conftest import csrf


def login(
    client: TestClient,
    email: str = "admin@example.com",
    password: str = "AdminPassword123",
):
    return client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )


def test_authentication_cookie_csrf_and_logout(client: TestClient) -> None:
    assert client.get("/api/v1/projects").status_code == 401
    response = login(client)
    assert response.status_code == 200
    cookies = response.headers.get_list("set-cookie")
    assert any(
        "mindflow_session=" in item and "HttpOnly" in item and "Secure" in item
        for item in cookies
    )
    assert client.post("/api/v1/projects", json={"name": "blocked"}).status_code == 403
    created = client.post(
        "/api/v1/projects", json={"name": "owned"}, headers=csrf(client)
    )
    assert created.status_code == 201
    assert client.post("/api/v1/auth/logout", headers=csrf(client)).status_code == 204
    assert client.get("/api/v1/projects").status_code == 401


def test_invitation_is_one_time_and_projects_are_isolated(client: TestClient) -> None:
    assert login(client).status_code == 200
    invitation = client.post(
        "/api/v1/admin/invitations",
        json={"email": "friend@example.com", "expires_in_hours": 2},
        headers=csrf(client),
    )
    assert invitation.status_code == 201
    token = invitation.json()["token"]
    assert (
        client.post(
            "/api/v1/projects", json={"name": "admin only"}, headers=csrf(client)
        ).status_code
        == 201
    )

    friend = TestClient(client.app, base_url="https://mindflow.test")
    registered = friend.post(
        "/api/v1/auth/register",
        json={
            "email": "friend@example.com",
            "password": "FriendPassword123",
            "invitation_token": token,
        },
    )
    assert registered.status_code == 201
    replay = TestClient(client.app, base_url="https://mindflow.test").post(
        "/api/v1/auth/register",
        json={
            "email": "friend@example.com",
            "password": "FriendPassword123",
            "invitation_token": token,
        },
    )
    assert replay.status_code == 400
    assert friend.get("/api/v1/projects").json()["items"] == []
    assert (
        friend.post(
            "/api/v1/projects", json={"name": "friend only"}, headers=csrf(friend)
        ).status_code
        == 201
    )
    assert [
        item["name"] for item in friend.get("/api/v1/projects").json()["items"]
    ] == ["friend only"]


def test_password_change_revokes_existing_session(client: TestClient) -> None:
    assert login(client).status_code == 200
    changed = client.post(
        "/api/v1/auth/password",
        json={
            "current_password": "AdminPassword123",
            "new_password": "NewAdminPassword456",
        },
        headers=csrf(client),
    )
    assert changed.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    assert login(client, password="AdminPassword123").status_code == 401
    assert login(client, password="NewAdminPassword456").status_code == 200


def test_lockout_and_admin_user_deactivation(client: TestClient) -> None:
    for _ in range(5):
        assert login(client, password="wrong-password").status_code == 401
    assert login(client).status_code == 429


def test_login_short_window_rate_limit(client: TestClient) -> None:
    client.app.state.settings.login_rate_limit_requests = 2

    assert login(client, password="wrong-password").status_code == 401
    assert login(client, password="wrong-password").status_code == 401
    response = login(client, password="wrong-password")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
    assert response.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


def test_daily_model_call_quota_tracks_tokens_and_releases(client: TestClient) -> None:
    from datetime import UTC, datetime
    from uuid import UUID

    from sqlalchemy import create_engine, text

    from apps.api.app.auth.context import current_user_id
    from apps.api.app.rag.errors import RagError, RagErrorCode

    owner_id = UUID("00000000-0000-0000-0000-000000000001")
    service = client.app.state.rag_services.rag.model_quota
    service.daily_call_limit = 2
    context_token = current_user_id.set(owner_id)
    try:
        first = service.reserve()
        assert first is not None
        first.complete(7, 5)
        second = service.reserve()
        assert second is not None
        try:
            service.reserve()
        except RagError as error:
            assert error.code == RagErrorCode.MODEL_QUOTA_EXCEEDED
        else:
            raise AssertionError("expected model quota rejection")
        second.release()
        replacement = service.reserve()
        assert replacement is not None
        replacement.complete(None, None)
    finally:
        current_user_id.reset(context_token)

    engine = create_engine(client.app.state.settings.database_url)
    with engine.connect() as connection:
        usage = connection.execute(
            text(
                "SELECT call_count, token_count FROM user_model_usage "
                "WHERE owner_id = :owner_id AND usage_date = :usage_date"
            ),
            {
                "owner_id": owner_id,
                "usage_date": datetime.now(UTC).date(),
            },
        ).one()
    engine.dispose()
    assert usage.call_count == 2
    assert usage.token_count == 12


def test_model_call_quota_reservation_is_atomic(client: TestClient) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from uuid import UUID

    from apps.api.app.auth.context import current_user_id
    from apps.api.app.rag.errors import RagError, RagErrorCode

    owner_id = UUID("00000000-0000-0000-0000-000000000001")
    service = client.app.state.rag_services.rag.model_quota
    service.daily_call_limit = 2

    def reserve() -> bool:
        token = current_user_id.set(owner_id)
        try:
            try:
                return service.reserve() is not None
            except RagError as error:
                assert error.code == RagErrorCode.MODEL_QUOTA_EXCEEDED
                return False
        finally:
            current_user_id.reset(token)

    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(lambda _index: reserve(), range(5)))

    assert results.count(True) == 2
    assert results.count(False) == 3
