"""Fail-closed guard before staging startup migrations.

This module is executed by the container entrypoints before Alembic. It does
not run migrations itself and never prints connection strings or credentials.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import sys
from collections.abc import Callable, Mapping
from contextlib import contextmanager

from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError


class MigrationGuardError(RuntimeError):
    """A staging migration safety requirement was not satisfied."""


def migrations_enabled(value: str | None) -> bool:
    """Only an explicit ``true`` enables staging migrations."""
    normalized = (value or "").strip().lower()
    if normalized in {"", "false"}:
        return False
    if normalized == "true":
        return True
    raise MigrationGuardError(
        "STAGING_MIGRATIONS_ENABLED must be either true or false"
    )


def _settings_error() -> MigrationGuardError:
    return MigrationGuardError(
        "Invalid application configuration; check DATABASE_URL, SECRET_KEY, "
        "COOKIE_SECURE, CORS_ORIGINS and DEBUG"
    )


def _load_settings() -> None:
    try:
        from app.core.config import Settings

        Settings()
    except ValidationError:
        # Never surface Pydantic's input values, which may include secrets.
        raise _settings_error() from None


@contextmanager
def _connect_postgres(database_url: str):
    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 10},
    )
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()


def _query_identity(connection: Connection) -> tuple[str, str | None]:
    connection.execute(text("SET statement_timeout = 10000"))
    row = connection.execute(
        text(
            "SELECT current_database(), host(inet_server_addr()), "
            "inet_server_port()"
        )
    ).one()
    return str(row[0]), (str(row[1]) if row[1] is not None else None)


def _normalized_address(value: str) -> str:
    # ``host(inet_server_addr())`` has no mask, but tolerate a CIDR suffix in
    # case a caller supplies PostgreSQL's raw inet text representation.
    return str(ipaddress.ip_address(value.split("/", 1)[0]))


def _resolved_addresses(host: str) -> set[str]:
    try:
        return {
            _normalized_address(info[4][0])
            for info in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
        }
    except (OSError, ValueError):
        raise MigrationGuardError(
            "Could not resolve STAGING_EXPECTED_HOST"
        ) from None


def verify_database_identity(
    *,
    actual_database: str,
    actual_host: str | None,
    expected_database: str,
    expected_host: str,
) -> None:
    """Compare connected server identity without logging either value."""
    if not expected_database.strip() or not expected_host.strip():
        raise MigrationGuardError(
            "STAGING_EXPECTED_DATABASE and STAGING_EXPECTED_HOST are required"
        )
    if actual_database != expected_database:
        raise MigrationGuardError("Staging database identity mismatch")
    if not actual_host:
        raise MigrationGuardError("Could not determine the connected server host")
    try:
        normalized_actual = _normalized_address(actual_host)
    except ValueError:
        raise MigrationGuardError(
            "Could not interpret the connected server host"
        ) from None
    if normalized_actual not in _resolved_addresses(expected_host):
        raise MigrationGuardError("Staging database host identity mismatch")


def _staging_target(
    environment: Mapping[str, str],
    settings_loader: Callable[[], None] | None,
) -> tuple[str, str, str]:
    (settings_loader or _load_settings)()

    if not migrations_enabled(environment.get("STAGING_MIGRATIONS_ENABLED")):
        raise MigrationGuardError(
            "Staging migrations are disabled; set STAGING_MIGRATIONS_ENABLED=true "
            "for the first authorized deployment"
        )

    database_url = environment.get("DATABASE_URL", "")
    if not database_url.startswith("postgresql+psycopg://"):
        raise MigrationGuardError(
            "Staging migrations require a postgresql+psycopg DATABASE_URL"
        )

    expected_database = environment.get("STAGING_EXPECTED_DATABASE", "").strip()
    expected_host = environment.get("STAGING_EXPECTED_HOST", "").strip()
    if not expected_database or not expected_host:
        raise MigrationGuardError(
            "STAGING_EXPECTED_DATABASE and STAGING_EXPECTED_HOST are required"
        )
    return database_url, expected_database, expected_host


def verify_staging_database_connection(
    connection: Connection,
    *,
    expected_database: str,
    expected_host: str,
) -> None:
    """Verify identity using the exact connection Alembic will use."""
    actual_database, actual_host = _query_identity(connection)
    verify_database_identity(
        actual_database=actual_database,
        actual_host=actual_host,
        expected_database=expected_database,
        expected_host=expected_host,
    )


def check_staging_migration_safety(
    environment: Mapping[str, str],
    *,
    connect_factory: Callable[[str], object] | None = None,
    settings_loader: Callable[[], None] | None = None,
) -> None:
    """Raise unless staging is explicitly authorized and identity is verified."""
    if environment.get("ENVIRONMENT", "").strip().lower() != "staging":
        return

    database_url, expected_database, expected_host = _staging_target(
        environment, settings_loader
    )
    connector = connect_factory or _connect_postgres
    try:
        with connector(database_url) as connection:
            verify_staging_database_connection(
                connection,
                expected_database=expected_database,
                expected_host=expected_host,
            )
    except MigrationGuardError:
        raise
    except (SQLAlchemyError, OSError, TimeoutError):
        raise MigrationGuardError(
            "Could not verify staging database identity; connection failed or timed out"
        ) from None


def run_staging_migrations(
    environment: Mapping[str, str],
    *,
    connect_factory: Callable[[str], object] | None = None,
    settings_loader: Callable[[], None] | None = None,
    config_factory: Callable[[], object] | None = None,
    upgrade_command: Callable[[object, str], None] | None = None,
) -> bool:
    """Verify and migrate through one long-lived SQLAlchemy connection.

    Returns False when the environment is not staging; startup then keeps its
    existing non-staging Alembic behavior.
    """
    if environment.get("ENVIRONMENT", "").strip().lower() != "staging":
        return False

    database_url, expected_database, expected_host = _staging_target(
        environment, settings_loader
    )
    connector = connect_factory or _connect_postgres
    make_config = config_factory
    if make_config is None:
        from alembic.config import Config

        def make_config():
            return Config("alembic.ini")

    upgrade = upgrade_command
    if upgrade is None:
        from alembic import command

        upgrade = command.upgrade

    phase = "connect"
    try:
        with connector(database_url) as connection:
            phase = "verify"
            verify_staging_database_connection(
                connection,
                expected_database=expected_database,
                expected_host=expected_host,
            )
            # End the read transaction but keep the verified connection open so
            # Alembic owns a clean migration transaction.
            connection.rollback()
            phase = "migrate"
            config = make_config()
            config.attributes["connection"] = connection
            upgrade(config, "head")
    except MigrationGuardError:
        raise
    except (SQLAlchemyError, OSError, TimeoutError):
        if phase == "migrate":
            raise
        raise MigrationGuardError(
            "Could not verify staging database identity; connection failed or timed out"
        ) from None
    return True


def main() -> int:
    try:
        check_staging_migration_safety(os.environ)
    except MigrationGuardError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception:  # noqa: BLE001 - startup boundary must fail closed
        print(
            "ERROR: Staging migration safety verification failed.",
            file=sys.stderr,
        )
        return 1
    print("Staging migration safety verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
