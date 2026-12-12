"""Production configuration must fail closed."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

PROD = {
    "environment": "production",
    "database_url": "postgresql+psycopg://asset:test@db.example.com/asset",
    "secret_key": "x" * 64,
    "cookie_secure": True,
    "cors_origins": ["https://assetaihub.ir"],
    "debug": False,
}


def _settings(**overrides):
    return Settings(_env_file=None, **{**PROD, **overrides})


def test_hardened_production_configuration_is_accepted():
    settings = _settings()
    assert settings.environment == "production"
    assert settings.cookie_secure is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"database_url": "sqlite:///./asset.db"},
        {"secret_key": "dev-insecure-change-me"},
        {"secret_key": "short"},
        {"cookie_secure": False},
        {"cors_origins": []},
        {"cors_origins": ["http://localhost:3000"]},
        {"cors_origins": ["http://assetaihub.ir"]},
        {"debug": True},
    ],
)
def test_insecure_production_configuration_is_rejected(overrides):
    with pytest.raises(ValidationError):
        _settings(**overrides)


def test_validation_error_does_not_echo_secret_values():
    marker = "AUDIT_SECRET_MARKER_" + ("x" * 40)
    with pytest.raises(ValidationError) as exc:
        _settings(database_url="sqlite:///./asset.db", secret_key=marker)
    assert marker not in str(exc.value)


def test_non_production_keeps_sqlite_dev_support():
    settings = Settings(
        _env_file=None,
        environment="development",
        database_url="sqlite:///./asset.db",
    )
    assert settings.is_sqlite is True
