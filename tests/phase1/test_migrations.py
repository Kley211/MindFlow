from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

EXPECTED_TABLES = {
    "alembic_version",
    "documents",
    "chunks",
    "document_jobs",
    "chat_sessions",
    "chat_messages",
    "notes",
    "projects",
    "user_model_usage",
}


def test_upgrade_is_repeatable(database_url: str) -> None:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    engine = create_engine(database_url)
    try:
        assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())
        command.check(config)
    finally:
        engine.dispose()


def test_downgrade_and_reupgrade(database_url: str) -> None:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)
