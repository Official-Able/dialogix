from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.core.config import settings


def test_fresh_database_migrates_to_head(tmp_path, monkeypatch):
    database = tmp_path / "migration-gate.db"
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{database.as_posix()}")
    backend_root = Path(__file__).resolve().parents[1]
    config = Config(str(backend_root / "alembic.ini"))
    config.set_main_option("script_location", str(backend_root / "alembic"))

    command.upgrade(config, "head")

    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        tables = {
            row[0]
            for row in connection.execute(
                text("SELECT name FROM sqlite_master WHERE type = 'table'")
            )
        }
    assert revision == "20261119_0022"
    assert {
        "payment_checkouts",
        "auth_sessions",
        "security_throttle_events",
        "email_outbox",
        "privacy_requests",
    } <= tables
