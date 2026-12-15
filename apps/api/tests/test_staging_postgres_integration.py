"""PostgreSQL-only identity and supplied-connection migration checks."""

from __future__ import annotations

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text

from alembic import command
from app.core.config import settings
from app.deployment.staging_guard import (
    MigrationGuardError,
    verify_staging_database_connection,
)

pytestmark = pytest.mark.skipif(
    not settings.database_url.startswith("postgresql"),
    reason="PostgreSQL integration test",
)


def test_real_postgres_identity_and_rejections():
    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            database, host = connection.execute(
                text("SELECT current_database(), host(inet_server_addr())")
            ).one()
            assert host
            verify_staging_database_connection(
                connection,
                expected_database=str(database),
                expected_host=str(host),
            )
            with pytest.raises(MigrationGuardError, match="database identity"):
                verify_staging_database_connection(
                    connection,
                    expected_database="definitely_not_the_database",
                    expected_host=str(host),
                )
            with pytest.raises(MigrationGuardError, match="host identity"):
                verify_staging_database_connection(
                    connection,
                    expected_database=str(database),
                    expected_host="192.0.2.1",
                )
    finally:
        engine.dispose()


def test_alembic_uses_supplied_postgres_connection(monkeypatch):
    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            # If env.py ignores the supplied connection it will try this
            # unreachable URL and fail.
            monkeypatch.setattr(
                settings,
                "database_url",
                "postgresql+psycopg://invalid.invalid/never",
            )
            config = Config("alembic.ini")
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            assert connection.closed is False
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()
