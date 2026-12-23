"""Staging and production configuration must fail closed."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

SECURE = {
    "database_url": "postgresql+psycopg://asset:test@db.example.com/asset",
    "secret_key": "x" * 64,
    "cookie_secure": True,
    "cors_origins": ["https://assetaihub.ir"],
    "debug": False,
}


def _settings(environment: str, **overrides):
    return Settings(
        _env_file=None,
        environment=environment,
        **{**SECURE, **overrides},
    )


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_hardened_server_configuration_is_accepted(environment):
    settings = _settings(environment)
    assert settings.environment == environment
    assert settings.cookie_secure is True


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize(
    "overrides",
    [
        {"database_url": "sqlite:///./asset.db"},
        {"database_url": "postgresql://asset:test@db.example.com/asset"},
        {"database_url": "postgresql+asyncpg://asset:test@db.example.com/asset"},
        {"secret_key": ""},
        {"secret_key": "dev-insecure-change-me"},
        {"secret_key": "short"},
        {"cookie_secure": False},
        {"cors_origins": []},
        {"cors_origins": ["*"]},
        {"cors_origins": ["https://*.example.com"]},
        {"cors_origins": ["http://localhost:3000"]},
        {"cors_origins": ["https://127.0.0.2:3000"]},
        {"cors_origins": ["https://[::1]:3000"]},
        {"cors_origins": ["https://0.0.0.0:3000"]},
        {"cors_origins": ["http://assetaihub.ir"]},
        {"debug": True},
    ],
)
def test_insecure_server_configuration_is_rejected(environment, overrides):
    with pytest.raises(ValidationError):
        _settings(environment, **overrides)


def test_staging_error_is_actionable_and_does_not_echo_secrets():
    marker = "AUDIT_SECRET_MARKER_" + ("x" * 40)
    with pytest.raises(ValidationError) as exc:
        _settings(
            "staging",
            database_url="sqlite:///./asset.db",
            secret_key=marker,
        )
    rendered = str(exc.value)
    assert "Invalid staging configuration" in rendered
    assert marker not in rendered


def test_development_keeps_sqlite_dev_support():
    settings = Settings(
        _env_file=None,
        environment="development",
        database_url="sqlite:///./asset.db",
    )
    assert settings.is_sqlite is True


# --- Pilot (isolated SSH-tunnel VPS pilot): validated, but HTTP localhost only ---

PILOT_SECURE = {
    "database_url": "postgresql+psycopg://asset:test@db:5432/asset_pilot",
    "secret_key": "x" * 64,
    "cookie_secure": False,
    "cors_origins": ["http://localhost:3000"],
    "debug": False,
}


def _pilot(**overrides):
    return Settings(
        _env_file=None,
        environment="pilot",
        **{**PILOT_SECURE, **overrides},
    )


def test_pilot_configuration_is_accepted():
    settings = _pilot()
    assert settings.environment == "pilot"
    assert settings.cookie_secure is False  # permitted for tunnel-only pilot


@pytest.mark.parametrize("origin", ["http://127.0.0.1:3000", "http://app.localhost:3000"])
def test_pilot_loopback_http_origins_accepted(origin):
    assert _pilot(cors_origins=[origin]).cors_origins == [origin]


@pytest.mark.parametrize(
    "overrides",
    [
        {"secret_key": ""},
        {"secret_key": "dev-insecure-change-me"},
        {"secret_key": "short"},
        {"debug": True},
        {"database_url": "sqlite:///./asset.db"},
        {"database_url": "postgresql://asset:test@db:5432/asset_pilot"},
        {"cors_origins": []},
        {"cors_origins": ["*"]},
        {"cors_origins": ["http://assetaihub.ir"]},
        {"cors_origins": ["http://192.168.1.10:3000"]},
        {"cors_origins": ["https://localhost:3000"]},
        {"cors_origins": ["https://assetaihub.ir"]},
    ],
)
def test_insecure_pilot_configuration_is_rejected(overrides):
    with pytest.raises(ValidationError):
        _pilot(**overrides)


def test_pilot_error_is_actionable_and_does_not_echo_secrets():
    marker = "AUDIT_SECRET_MARKER_" + ("y" * 40)
    with pytest.raises(ValidationError) as exc:
        _pilot(secret_key=marker, database_url="sqlite:///./asset.db")
    rendered = str(exc.value)
    assert "Invalid pilot configuration" in rendered
    assert marker not in rendered
