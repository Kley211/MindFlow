import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from apps.api.app.config import Settings
from apps.api.app.main import create_app


@pytest.fixture(scope="session")
def database_url() -> str:
    value = os.environ.get("DATABASE_URL")
    if not value:
        pytest.skip("V2 database tests run in Docker")
    return value


@pytest.fixture
def client(database_url: str, tmp_path) -> Iterator[TestClient]:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE security_events, auth_sessions, invitations, projects, users CASCADE"
            )
        )
        connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, is_admin) VALUES ('00000000-0000-0000-0000-000000000001', 'admin@example.com', '!bootstrap-required', true)"
            )
        )
    engine.dispose()
    settings = Settings(
        database_url=database_url,
        storage_root=str(tmp_path / "files"),
        auth_enabled=True,
        initial_admin_email="admin@example.com",
        initial_admin_password="AdminPassword123",
        cookie_secure=True,
    )
    with TestClient(
        create_app(settings, {}), base_url="https://mindflow.test"
    ) as test_client:
        yield test_client


def csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("mindflow_csrf") or ""}
