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
