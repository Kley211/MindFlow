import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from apps.api.app.db.uow import SqlAlchemyUnitOfWork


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
        connection.execute(
            text(
                "TRUNCATE notes, chat_messages, chat_sessions, document_jobs, chunks, documents CASCADE"
            )
        )
    yield
    with migrated_engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE notes, chat_messages, chat_sessions, document_jobs, chunks, documents CASCADE"
            )
        )


@pytest.fixture
def session_factory(migrated_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=migrated_engine, expire_on_commit=False, autoflush=False)


@pytest.fixture
def uow_factory(session_factory: sessionmaker[Session], clean_database: None):
    return lambda: SqlAlchemyUnitOfWork(session_factory)
