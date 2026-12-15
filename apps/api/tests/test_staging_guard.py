"""Staging migration authorization and database-identity guard tests."""

from __future__ import annotations

import socket
from contextlib import contextmanager

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import InvalidRequestError

from alembic import command
from app.core.config import settings
from app.deployment.staging_guard import (
    MigrationGuardError,
    check_staging_migration_safety,
    migrations_enabled,
    run_staging_migrations,
    verify_database_identity,
)

STAGING_ENV = {
    "ENVIRONMENT": "staging",
    "DATABASE_URL": "postgresql+psycopg://user:pass@db.example.com/asset_staging",
    "STAGING_MIGRATIONS_ENABLED": "true",
    "STAGING_EXPECTED_DATABASE": "asset_staging",
    "STAGING_EXPECTED_HOST": "db.example.com",
}


class _Result:
    def __init__(self, database: str, host: str | None):
        self.database = database
        self.host = host

    def one(self):
        return self.database, self.host, 5432


class _Connection:
    def __init__(self, database: str, host: str | None):
        self.database = database
        self.host = host

    def execute(self, _statement):
        return _Result(self.database, self.host)

    def rollback(self):
        return None


def _connect(database: str = "asset_staging", host: str | None = "10.0.0.5"):
    @contextmanager
    def factory(_url):
        yield _Connection(database, host)

    return factory


def _no_settings():
    raise AssertionError("settings must not load for non-staging environments")


def _no_connect(_url):
    raise AssertionError("connection must not be opened")


def test_enabled_flag_defaults_false_and_accepts_only_true():
    assert migrations_enabled(None) is False
    assert migrations_enabled("") is False
    assert migrations_enabled("false") is False
    assert migrations_enabled("TRUE") is True
    with pytest.raises(MigrationGuardError):
        migrations_enabled("yes")


@pytest.mark.parametrize("environment", ["production", "development", "test"])
def test_non_staging_does_not_depend_on_staging_variables(environment):
    check_staging_migration_safety(
        {"ENVIRONMENT": environment},
        settings_loader=_no_settings,
        connect_factory=_no_connect,
    )


def test_staging_environment_is_case_and_space_insensitive():
    env = {
        **STAGING_ENV,
        "ENVIRONMENT": " Staging ",
        "STAGING_MIGRATIONS_ENABLED": "false",
    }
    with pytest.raises(MigrationGuardError, match="disabled"):
        check_staging_migration_safety(
            env,
            settings_loader=lambda: None,
            connect_factory=_no_connect,
        )


def test_missing_authorization_blocks_staging_before_connection():
    env = {**STAGING_ENV}
    env.pop("STAGING_MIGRATIONS_ENABLED")
    with pytest.raises(MigrationGuardError, match="disabled"):
        check_staging_migration_safety(
            env,
            settings_loader=lambda: None,
            connect_factory=_no_connect,
        )


@pytest.mark.parametrize("value", ["false", "no", "1"])
def test_false_or_invalid_authorization_blocks(value):
    with pytest.raises(MigrationGuardError):
        check_staging_migration_safety(
            {**STAGING_ENV, "STAGING_MIGRATIONS_ENABLED": value},
            settings_loader=lambda: None,
            connect_factory=_no_connect,
        )


def test_missing_expected_identity_blocks():
    env = {**STAGING_ENV}
    env.pop("STAGING_EXPECTED_HOST")
    with pytest.raises(MigrationGuardError, match="STAGING_EXPECTED"):
        check_staging_migration_safety(
            env,
            settings_loader=lambda: None,
            connect_factory=_no_connect,
        )


def test_connection_failure_blocks(monkeypatch):
    def broken(_url):
        raise TimeoutError("timed out")

    with pytest.raises(MigrationGuardError, match="connection failed or timed out"):
        check_staging_migration_safety(
            STAGING_ENV,
            settings_loader=lambda: None,
            connect_factory=broken,
        )


def test_verified_identity_passes(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))
        ],
    )
    check_staging_migration_safety(
        STAGING_ENV,
        settings_loader=lambda: None,
        connect_factory=_connect(),
    )


def test_wrong_database_fails(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))
        ],
    )
    with pytest.raises(MigrationGuardError, match="database identity"):
        check_staging_migration_safety(
            STAGING_ENV,
            settings_loader=lambda: None,
            connect_factory=_connect(database="production"),
        )


def test_wrong_host_fails(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))
        ],
    )
    with pytest.raises(MigrationGuardError, match="host identity"):
        check_staging_migration_safety(
            STAGING_ENV,
            settings_loader=lambda: None,
            connect_factory=_connect(host="10.9.9.9"),
        )


def test_ipv6_addresses_are_normalized(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (
                socket.AF_INET6,
                socket.SOCK_STREAM,
                6,
                "",
                ("2001:0db8::1", 0, 0, 0),
            )
        ],
    )
    check_staging_migration_safety(
        STAGING_ENV,
        settings_loader=lambda: None,
        connect_factory=_connect(host="2001:db8::1"),
    )


def test_cidr_suffixed_address_is_normalized(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))
        ],
    )
    verify_database_identity(
        actual_database="asset_staging",
        actual_host="10.0.0.5/32",
        expected_database="asset_staging",
        expected_host="db.example.com",
    )


def test_invalid_server_address_is_rejected():
    with pytest.raises(MigrationGuardError, match="interpret"):
        verify_database_identity(
            actual_database="asset_staging",
            actual_host="not-an-ip",
            expected_database="asset_staging",
            expected_host="db.example.com",
        )


def test_dns_failure_blocks(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("dns down")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    with pytest.raises(MigrationGuardError, match="resolve"):
        check_staging_migration_safety(
            STAGING_ENV,
            settings_loader=lambda: None,
            connect_factory=_connect(),
        )


class _Config:
    def __init__(self):
        self.attributes = {}


def _tracked_connect(connection, calls):
    @contextmanager
    def factory(_url):
        calls.append(_url)
        connection.closed = False
        try:
            yield connection
        finally:
            connection.closed = True

    return factory


def test_runner_passes_the_exact_verified_connection_to_alembic(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))
        ],
    )
    connection = _Connection("asset_staging", "10.0.0.5")
    calls: list[str] = []
    observed = {}

    def upgrade(config, revision):
        observed["connection"] = config.attributes["connection"]
        observed["open_during_migration"] = not connection.closed
        observed["revision"] = revision

    assert (
        run_staging_migrations(
            STAGING_ENV,
            settings_loader=lambda: None,
            connect_factory=_tracked_connect(connection, calls),
            config_factory=_Config,
            upgrade_command=upgrade,
        )
        is True
    )
    assert len(calls) == 1
    assert observed == {
        "connection": connection,
        "open_during_migration": True,
        "revision": "head",
    }
    assert connection.closed is True


def test_runner_does_not_migrate_after_wrong_identity(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))
        ],
    )
    upgrade_called = False

    def upgrade(_config, _revision):
        nonlocal upgrade_called
        upgrade_called = True

    connection = _Connection("production", "10.0.0.5")
    with pytest.raises(MigrationGuardError):
        run_staging_migrations(
            STAGING_ENV,
            settings_loader=lambda: None,
            connect_factory=_tracked_connect(connection, []),
            config_factory=_Config,
            upgrade_command=upgrade,
        )
    assert upgrade_called is False
    assert connection.closed is True


def test_runner_closes_connection_after_migration_failure(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))
        ],
    )
    connection = _Connection("asset_staging", "10.0.0.5")
    calls: list[str] = []

    def upgrade(_config, _revision):
        raise InvalidRequestError("connection invalidated")

    with pytest.raises(InvalidRequestError):
        run_staging_migrations(
            STAGING_ENV,
            settings_loader=lambda: None,
            connect_factory=_tracked_connect(connection, calls),
            config_factory=_Config,
            upgrade_command=upgrade,
        )
    assert len(calls) == 1
    assert connection.closed is True


def test_runner_requires_authorization_before_connecting():
    env = {**STAGING_ENV, "STAGING_MIGRATIONS_ENABLED": "false"}
    with pytest.raises(MigrationGuardError, match="disabled"):
        run_staging_migrations(
            env,
            settings_loader=lambda: None,
            connect_factory=_no_connect,
            config_factory=_Config,
            upgrade_command=lambda *_: None,
        )


def test_alembic_env_uses_the_supplied_connection(monkeypatch):
    engine = create_engine("sqlite://")
    connection = engine.connect()
    config = Config("alembic.ini")
    config.attributes["connection"] = connection
    # If env.py ignores the supplied connection, it will try this unreachable DB.
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+psycopg://invalid.invalid/never",
    )
    try:
        command.upgrade(config, "head")
        table = connection.execute(
            text(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name='studio_projects'"
            )
        ).scalar_one()
        assert table == "studio_projects"
    finally:
        connection.close()
        engine.dispose()


def test_identity_verification_rejects_missing_host():
    with pytest.raises(MigrationGuardError, match="server host"):
        verify_database_identity(
            actual_database="asset_staging",
            actual_host=None,
            expected_database="asset_staging",
            expected_host="db.example.com",
        )
