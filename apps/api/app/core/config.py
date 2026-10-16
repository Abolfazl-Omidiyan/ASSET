"""Typed application settings — the single source of truth for configuration.

Replaces the previous ad-hoc ``.env`` file parser in the old ``main.py``.
Values come from (in priority order): process environment, then ``apps/api/.env``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# apps/api directory (app/core/config.py -> parents[2])
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8-sig",
        extra="ignore",
        case_sensitive=False,
    )

    # --- App metadata ---
    app_name: str = "ASSET AI"
    version: str = "2.2.0"
    environment: str = "development"  # development | staging | production
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # --- Database ---
    database_url: str = "sqlite:///./asset.db"
    # Connection pool sizing for server databases (ignored for SQLite).
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # --- Logging ---
    log_level: str = "INFO"
    # JSON logs are ideal for containers/aggregators; pretty text for local dev.
    log_json: bool = False

    # --- Redis (optional: cache, rate-limit). Empty => in-process fallback. ---
    redis_url: str = ""

    # --- Login rate limiting (failed attempts per window) ---
    login_rate_limit: int = 10
    login_rate_window_s: int = 300

    # --- Security ---
    secret_key: str = "dev-insecure-change-me"
    algorithm: str = "HS256"
    access_token_ttl_min: int = 30
    refresh_token_ttl_days: int = 14

    # --- CORS (comma-separated in .env) ---
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # --- LLM provider (OpenAI-compatible) ---
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_model_name: str = "gpt-4o"
    ai_request_timeout_s: int = 60

    # --- Guardrails ---
    max_chat_history: int = 12
    max_prompt_len: int = 4000

    # --- Agent platform (Phase 4) ---
    agent_max_retries: int = 2
    agent_retry_backoff_s: float = 1.5
    # Per-user, per-UTC-day ceiling on LLM calls (cost protection).
    max_daily_agent_calls: int = 300
    # Local moderation denylist on prompts + generated content.
    enable_moderation: bool = True
    # Off by default to keep generation cheap; the Verifier is deterministic.
    enable_llm_verifier: bool = False
    # Adaptive difficulty policy thresholds.
    level_min_attempts: int = 10
    level_promote_accuracy: int = 85
    level_demote_accuracy: int = 45
    # Streaming tutor guardrails.
    stream_max_tokens: int = 800

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
        """Accept either a JSON list or a comma-separated string."""
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return value  # let pydantic parse JSON
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
