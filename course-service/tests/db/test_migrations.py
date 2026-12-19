import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[2]


def alembic_config(database: Path) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{database}")
    config.attributes["configure_logger"] = False
    return config


def tables(database: Path) -> set[str]:
    with sqlite3.connect(database) as connection:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        return {name for (name,) in rows} - {"alembic_version"}


def indexes(database: Path) -> set[str]:
    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'ix_%'"
        )
        return {name for (name,) in rows}


def test_migrations_match_models_and_can_be_reverted(tmp_path: Path) -> None:
    database = tmp_path / "migrations.sqlite"
    config = alembic_config(database)

    command.upgrade(config, "head")
    command.check(config)
    assert {"submissions", "students"} <= tables(database)
    assert "ix_submissions_student_id" in indexes(database)

    command.downgrade(config, "-1")
    assert "students" not in tables(database)

    command.downgrade(config, "0001")
    assert indexes(database) == set()
    assert "submissions" in tables(database)

    command.downgrade(config, "base")
    assert tables(database) == set()
