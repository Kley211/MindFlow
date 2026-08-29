import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.db.uow import SqlAlchemyUnitOfWork


@pytest.fixture(scope="session")
def database_url() -> str:
    value = os.environ.get("DATABASE_URL")
    if value is None:
        pytest.skip("Phase4 PostgreSQL tests run through scripts/phase4-test.ps1")
    return value


@pytest.fixture(scope="session")
def chroma_url() -> str:
    value = os.environ.get("CHROMA_URL")
    if value is None:
        pytest.skip("Phase4 Chroma tests run through scripts/phase4-test.ps1")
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
    statement = text(
        "TRUNCATE notes, chat_messages, chat_sessions, document_jobs, chunks, documents CASCADE"
    )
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
def storage_root(tmp_path: Path) -> Path:
    return tmp_path / "storage"
