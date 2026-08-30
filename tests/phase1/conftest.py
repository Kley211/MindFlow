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
from apps.api.app.projects.service import ProjectService
from apps.api.app.storage import SecureFileStorage


@pytest.fixture(scope="session")
def database_url() -> str:
    database_url = os.environ.get("DATABASE_URL")
    if database_url is None:
        pytest.skip("Phase1 PostgreSQL tests run through scripts/phase1-test.ps1")
    return database_url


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
    with migrated_engine.begin() as connection:
        connection.execute(text("TRUNCATE projects CASCADE"))
    yield
    with migrated_engine.begin() as connection:
        connection.execute(text("TRUNCATE projects CASCADE"))


@pytest.fixture
def session_factory(migrated_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=migrated_engine, expire_on_commit=False, autoflush=False)


@pytest.fixture
def uow_factory(session_factory: sessionmaker[Session], clean_database: None):
    return lambda: SqlAlchemyUnitOfWork(session_factory)


@pytest.fixture
def project_factory(uow_factory):
    def create(project_id: uuid.UUID | None = None) -> uuid.UUID:
        value = project_id or uuid.uuid4()
        with uow_factory() as uow:
            if uow.projects.get(value) is None:
                uow.projects.add(Project(id=value, name=f"Project {value}"))
                uow.commit()
        return value

    return create


class FakeVectorStore:
    def __init__(self) -> None:
        self.deleted_projects: list[str] = []

    def delete_project(self, project_id: str) -> None:
        self.deleted_projects.append(project_id)


@pytest.fixture
def storage_root(tmp_path: Path) -> Path:
    return tmp_path / "storage"


@pytest.fixture
def client(
    database_url: str,
    clean_database: None,
    session_factory: sessionmaker[Session],
    storage_root: Path,
) -> Iterator[TestClient]:
    settings = Settings(database_url=database_url, storage_root=str(storage_root))
    app = create_app(settings, {})
    vector_store = FakeVectorStore()
    app.state.project_service = ProjectService(
        lambda: SqlAlchemyUnitOfWork(session_factory),
        SecureFileStorage(storage_root),
        vector_store,  # type: ignore[arg-type]
    )
    app.state.test_vector_store = vector_store
    with TestClient(app) as test_client:
        yield test_client
