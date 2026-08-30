import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.config import Settings
from apps.api.app.db.models import Project
from apps.api.app.db.uow import SqlAlchemyUnitOfWork
from apps.api.app.main import create_app


@pytest.fixture(scope="session")
def database_url() -> str:
    value = os.environ.get("DATABASE_URL")
    if value is None:
        pytest.skip("Phase2 PostgreSQL tests run through scripts/phase2-test.ps1")
    return value


@pytest.fixture(scope="session")
def migrated_engine(database_url: str) -> Iterator[Engine]:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_engine(database_url, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture
def clean_database(migrated_engine: Engine) -> Iterator[None]:
    statement = text("TRUNCATE projects CASCADE")
    with migrated_engine.begin() as connection:
        connection.execute(statement)
    yield
    with migrated_engine.begin() as connection:
        connection.execute(statement)


@pytest.fixture
def session_factory(
    migrated_engine: Engine, clean_database: None
) -> sessionmaker[Session]:
    return sessionmaker(bind=migrated_engine, expire_on_commit=False, autoflush=False)


@pytest.fixture
def uow_factory(session_factory: sessionmaker[Session]):
    return lambda: SqlAlchemyUnitOfWork(session_factory)


@pytest.fixture
def project_factory(uow_factory):
    def create() -> uuid.UUID:
        with uow_factory() as uow:
            project = uow.projects.add(Project(name="Test project"))
            uow.commit()
            return project.id

    return create


@pytest.fixture
def storage_root(tmp_path: Path) -> Path:
    return tmp_path / "storage"


@pytest.fixture
def api_settings(database_url: str, storage_root: Path) -> Settings:
    return Settings(
        database_url=database_url,
        storage_root=str(storage_root),
        upload_max_file_bytes=1024 * 1024,
        upload_chunk_bytes=4096,
        project_max_files=20,
        project_max_bytes=1024 * 1024,
        project_max_pages=20,
    )


@pytest.fixture
def client(api_settings: Settings, clean_database: None) -> Iterator[TestClient]:
    with TestClient(create_app(api_settings, {})) as test_client:
        yield test_client
