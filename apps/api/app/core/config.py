"""Typed application settings — the single source of truth for configuration.

Replaces the previous ad-hoc ``.env`` file parser in the old ``main.py``.
Values come from (in priority order): process environment, then ``apps/api/.env``.
"""

from __future__ import annotations

import ipaddress
import json
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    EnvSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

# apps/api directory (app/core/config.py -> parents[2])
BASE_DIR = Path(__file__).resolve().parents[2]

# Fields whose env value is a comma-separated string rather than JSON.
# pydantic-settings (<2.3) JSON-decodes ``list`` fields from the environment
# *before* field validators run, so we bypass decoding for these and let the
# validator below split the string.
_CSV_LIST_FIELDS = frozenset(
    {"cors_origins", "admin_emails", "ai_model_fallbacks", "game_media_allowed_hosts"}
)


class _CsvListMixin:
    def prepare_field_value(
        self, field_name: str, field: Any, value: Any, value_is_complex: bool
    ) -> Any:
        if field_name in _CSV_LIST_FIELDS and isinstance(value, str):
            return value
        return super().prepare_field_value(  # type: ignore[misc]
            field_name, field, value, value_is_complex
        )


class CsvEnvSettingsSource(_CsvListMixin, EnvSettingsSource):
    """Env source that lets comma-separated list fields skip JSON decoding."""


class CsvDotEnvSettingsSource(_CsvListMixin, DotEnvSettingsSource):
    """``.env`` source mirroring :class:`CsvEnvSettingsSource`."""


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
    environment: str = "development"  # development | staging | production | pilot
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

    # --- Durable AI Studio jobs ---
    studio_job_lease_seconds: int = 900
    studio_job_heartbeat_seconds: int = 30
    studio_job_stream_timeout_seconds: int = 900
    # Phase 9C builder foundation: "mock" deterministic executor for now;
    # "sandbox" (Render Sandboxes) is reserved for 9C-2 and fails closed.
    studio_builder_enabled: bool = True
    studio_builder_executor: str = "mock"
    # Phase 9C-3: real agent ("llm") vs deterministic stub ("stub", default).
    studio_builder_agent: str = "stub"
    # Tool-calling transport for the builder agent: "openai" (default, direct
    # OpenAI-compatible loop) or "pydantic_ai" (PydanticAI typed-tool agent).
    # Selected once per agent run; never switched mid-run.
    studio_builder_transport: str = "openai"
    # Phase 9C-3 safety gate: sandbox execution stays DISABLED until the E1
    # live Render verification and E2 provider probe pass (see 9C-2 report).
    studio_builder_sandbox_enabled: bool = False
    # Local artifact store root for built bundles; empty = system temp dir.
    studio_builder_artifact_dir: str = ""
    # Phase 9C-5A GitHub Actions executor (disabled by default; requires the
    # explicit enable flag below plus a fine-grained PAT in env — server-side
    # only, never exposed to runners or browsers).
    studio_builder_github_enabled: bool = False
    studio_builder_github_repo: str = "Abolfazl-Omidiyan/ASSET"
    studio_builder_github_workflow: str = "builder-build.yml"
    studio_builder_public_base_url: str = ""
    # Phase 9C-5B (R4): dedicated HMAC secret for signed bundle URLs.
    # Deliberately NO fallback to the PAT or SECRET_KEY (key separation);
    # empty = bundle delivery fails closed.
    studio_builder_bundle_secret: str = ""
    github_builder_token: str = ""
    # Phase VPS-3/5A: origin allowed to frame built-app previews via CSP
    # frame-ancestors (e.g. "http://localhost:3000" for the tunnel pilot, or
    # the public Studio origin). Empty = 'self' (preview served same-origin
    # through the web proxy).
    studio_preview_parent_origin: str = ""

    # --- Login rate limiting (failed attempts per window) ---
    login_rate_limit: int = 10
    login_rate_window_s: int = 300

    # --- Public game evaluation (per token/round/client) ---
    # A correctness response is necessarily a small answer oracle; keep the
    # per-round budget tight enough to make brute forcing impractical while
    # leaving room for a retry after a dropped connection.
    game_round_attempt_limit: int = 10
    game_round_attempt_window_s: int = 300

    # External hosts allowed to serve mini-game media. Empty means external
    # game media is rejected; application-managed /public paths still work.
    game_media_allowed_hosts: list[str] = []

    # --- Security ---
    secret_key: str = "dev-insecure-change-me"
    algorithm: str = "HS256"
    access_token_ttl_min: int = 30
    refresh_token_ttl_days: int = 14

    # --- Refresh-token cookie hardening ---
    # The refresh JWT is issued ONLY as an httpOnly cookie (never in the JSON
    # body), so XSS-stored scripts and localStorage scrapes cannot replay it.
    # SameSite=Lax blocks cross-site sending; flip cookie_secure on behind TLS.
    refresh_cookie_name: str = "asset_refresh"
    cookie_secure: bool = False

    # --- CORS (comma-separated in .env) ---
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # --- Admin bootstrap (comma-separated emails auto-promoted to admin) ---
    admin_emails: list[str] = []

    # --- Data retention (days; purge deletes rows older than this) ---
    retention_chat_days: int = 365
    retention_agent_run_days: int = 365
    # Studio job events of terminal jobs: kept for replay/recovery, then
    # purged in bounded batches. 0 disables this purge.
    retention_job_events_days: int = 90
    retention_job_events_batch: int = 1000

    # --- LLM provider (OpenAI-compatible) ---
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_model_name: str = "gpt-4o"
    # Dual-credential split (additive): per-surface credentials/models. Each
    # surface falls back ONLY to the legacy shared pair above, never to the
    # other surface's credential. Empty = inherit legacy behaviour exactly.
    studio_ai_api_key: str = ""
    studio_ai_model_name: str = ""
    companion_ai_api_key: str = ""
    companion_ai_model_name: str = ""
    # Optional faster model for latency-sensitive tutor chat; empty => ai_model_name.
    ai_tutor_model_name: str = ""
    ai_vision_model_name: str = ""
    ai_vision_model_fallbacks: list[str] = []
    # Failover ids (comma-separated in .env) for the day a provider retires the
    # configured model — NVIDIA removed nemotron-3-super mid-October 2026 and
    # every tutor turn started 404ing. When the primary answers "not found",
    # the next known-good id takes over and is remembered for the process.
    ai_model_fallbacks: list[str] = [
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
    ]
    ai_request_timeout_s: int = 60
    # Ask reasoning-capable models to skip hidden chain-of-thought, which is the
    # single biggest latency win (Nemotron/vLLM "chat_template_kwargs" convention).
    # Disable for providers that reject unknown body fields (e.g. OpenAI).
    #
    # NOTE: the tutor's streamed turns forcefully request thinking=off. Earlier
    # the flag here GATED that behaviour, so an environment missing this var
    # silently re-enabled reasoning and every tutor turn stalled behind hidden
    # tokens the UI cannot show — the "keeps thinking" hang (figure 10).
    ai_disable_thinking: bool = False
    # Escape hatch: raw JSON merged into the request body (provider-specific knobs
    # such as {"reasoning_effort": "low"}). Takes precedence over the flag above.
    ai_extra_body: str = ""

    # --- Guardrails ---
    max_chat_history: int = 12
    max_prompt_len: int = 4000

    # --- Agent platform (Phase 4) ---
    agent_max_retries: int = 2
    agent_retry_backoff_s: float = 1.5
    # Wall-clock ceiling for one builder/provider retry loop (in addition to
    # the count limit above and the hard Retry-After cap).
    agent_retry_budget_s: float = 30.0
    # Per-user, per-UTC-day ceiling on LLM calls (cost protection).
    max_daily_agent_calls: int = 300
    # Per-surface ceilings (dual-credential architecture). 0 = inherit the
    # shared max_daily_agent_calls above, preserving legacy behaviour.
    studio_max_daily_agent_calls: int = 0
    companion_max_daily_agent_calls: int = 0
    # Local moderation denylist on prompts + generated content.
    enable_moderation: bool = True
    # Off by default to keep generation cheap; the Verifier is deterministic.
    enable_llm_verifier: bool = False
    # Adaptive difficulty policy thresholds.
    level_min_attempts: int = 10
    level_promote_accuracy: int = 85
    level_demote_accuracy: int = 45
    # Streaming tutor guardrails. 1200 (≈900 words) so pasted-essay feedback is
    # no longer chopped mid-word by the old 400 budget.
    stream_max_tokens: int = 1200
    # Provider stream liveness (figure 10): no *content* token for this long
    # aborts the attempt with a clean, visible error instead of idling until a
    # proxy silently drops the connection and the UI spins forever. Cold model
    # queues measured up to ~60s to the first token, so 110 covers them while
    # still bounding the wait.
    ai_stream_read_timeout_s: float = 110.0
    ai_stream_silence_s: float = 110.0
    # Keepalive cadence: SSE ping every N seconds while the provider thinks.
    ai_stream_heartbeat_s: float = 8.0
    # Whole-turn budget for buffered agent work (quiz/plan generation) behind
    # an SSE keepalive. It must cover the LLM layer's own bounded attempts
    # (attempts x read timeout + backoff); the old fixed 150s cut off valid
    # multi-attempt turns and surfaced a false "took too long" error while
    # the work thread kept running.
    agent_turn_deadline_s: float = 600.0
    # Max output tokens for a lightweight greeting/acknowledgement reply.
    quick_reply_max_tokens: int = 300
    # Max output tokens for the structured quiz/game turn.
    quiz_max_tokens: int = 900
    # A whole lesson plan (stages, CCQs, board work, answer keys) is a big
    # document — far beyond the quiz budget, or the JSON gets truncated and
    # cannot be parsed at all.
    lesson_max_tokens: int = 2600
    # Word-order grading: when a learner's arrangement differs from the stored key
    # but is built from exactly the same words, one cheap LLM call adjudicates
    # whether it is grammatical English. This is what stops valid alternative
    # word orders ("The CEO outlined the vision for sustainable strategic growth.")
    # from being marked wrong. Only runs on a mismatch, so an exact hit is free.
    word_order_judge_enabled: bool = True
    word_order_judge_max_tokens: int = 200

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Use CSV-aware env/.env sources (see ``_CSV_LIST_FIELDS``)."""
        return (
            init_settings,
            CsvEnvSettingsSource(settings_cls),
            CsvDotEnvSettingsSource(
                settings_cls,
                env_file=cls.model_config.get("env_file"),
                env_file_encoding=cls.model_config.get("env_file_encoding"),
            ),
            file_secret_settings,
        )

    @field_validator(
        "cors_origins",
        "admin_emails",
        "ai_model_fallbacks",
        "game_media_allowed_hosts",
        mode="before",
    )
    @classmethod
    def _split_list(cls, value: object) -> object:
        """Accept either a JSON list or a comma-separated string."""
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                try:
                    return json.loads(stripped)
                except json.JSONDecodeError:
                    return []
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _validate_production_configuration(self) -> Settings:
        environment = self.environment.strip().lower()
        if environment == "pilot":
            # Isolated SSH-tunnel pilot: validated like staging/production for
            # secrets/database/debug, but HTTP localhost CORS and
            # COOKIE_SECURE=false are permitted (no public TLS surface yet).
            pilot_problems: list[str] = []
            if not self.database_url.startswith("postgresql+psycopg://"):
                pilot_problems.append(
                    "DATABASE_URL must use postgresql+psycopg in pilot"
                )
            if (
                len(self.secret_key.strip()) < 32
                or self.secret_key == "dev-insecure-change-me"
            ):
                pilot_problems.append("SECRET_KEY must be a strong explicit value")
            if self.debug:
                pilot_problems.append("DEBUG must be false in pilot")
            if not self.cors_origins:
                pilot_problems.append("CORS_ORIGINS must list the pilot origin")
            else:
                for origin in self.cors_origins:
                    parsed = urlsplit(origin)
                    host = (parsed.hostname or "").lower()
                    is_local = host == "localhost" or host.endswith(".localhost")
                    if not is_local and host:
                        try:
                            is_local = ipaddress.ip_address(host).is_loopback
                        except ValueError:
                            pass
                    if "*" in origin or parsed.scheme != "http" or not is_local:
                        pilot_problems.append(
                            "CORS_ORIGINS must contain only explicit HTTP "
                            "localhost pilot origins"
                        )
                        break
            if pilot_problems:
                raise ValueError(
                    "Invalid pilot configuration: " + "; ".join(pilot_problems)
                )
            return self
        if environment not in {"staging", "production"}:
            return self

        problems: list[str] = []
        if not self.database_url.startswith("postgresql+psycopg://"):
            problems.append(
                f"DATABASE_URL must use postgresql+psycopg in {environment}"
            )
        if (
            len(self.secret_key.strip()) < 32
            or self.secret_key == "dev-insecure-change-me"
        ):
            problems.append("SECRET_KEY must be a strong explicit value")
        if not self.cookie_secure:
            problems.append(f"COOKIE_SECURE must be true in {environment}")
        if not self.cors_origins:
            problems.append(f"CORS_ORIGINS must list the {environment} origin")
        else:
            for origin in self.cors_origins:
                parsed = urlsplit(origin)
                host = (parsed.hostname or "").lower()
                unsafe_host = (
                    host == "localhost"
                    or host.endswith(".localhost")
                    or not host
                )
                if host and not unsafe_host:
                    try:
                        address = ipaddress.ip_address(host)
                        unsafe_host = (
                            address.is_loopback or address.is_unspecified
                        )
                    except ValueError:
                        pass
                if (
                    "*" in origin
                    or parsed.scheme != "https"
                    or unsafe_host
                ):
                    problems.append(
                        f"CORS_ORIGINS must contain only explicit HTTPS {environment} origins"
                    )
                    break
        if self.debug:
            problems.append(f"DEBUG must be false in {environment}")

        if problems:
            raise ValueError(
                f"Invalid {environment} configuration: " + "; ".join(problems)
            )
        return self

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def tutor_model(self) -> str:
        """Model used for the latency-sensitive tutor (Companion) chat."""
        return (
            self.ai_tutor_model_name
            or self.companion_ai_model_name
            or self.ai_model_name
        )

    @property
    def vision_model(self) -> str:
        """Model used for image/vision turns (must support image inputs)."""
        return self.ai_vision_model_name or self.ai_model_name

    def llm_extra_body(self, *, disable_thinking: bool = False) -> dict[str, Any]:
        """Provider-specific request-body extras (see ``ai_extra_body``).

        ``disable_thinking`` skips the model's hidden reasoning tokens; callers
        opt in for latency-sensitive paths (the tutor chat) and leave it off for
        quality-sensitive ones (the planner/generator/verifier pipeline).

        NOTE: the opt-in is honoured unconditionally. Earlier it was gated on
        ``ai_disable_thinking``, so an environment without that var silently
        re-enabled reasoning on every streamed tutor turn — minutes of hidden
        tokens the UI cannot show (figure 10's "keeps thinking").

        ``ai_disable_thinking`` is the operator-wide switch: when set, *every*
        call (including the planner/generator/verifier pipeline) runs without
        hidden reasoning. On reasoning models the pipeline's small JSON budget
        (e.g. 2000 completion tokens) was otherwise consumed entirely by
        reasoning (``finish_reason=length``, empty content), so generation
        failed with "no questions" — the reported Agent Studio bug. The
        per-call flag can still force it off on its own.
        """
        body: dict[str, Any] = {}
        if self.ai_extra_body.strip():
            try:
                parsed = json.loads(self.ai_extra_body)
                if isinstance(parsed, dict):
                    body.update(parsed)
            except json.JSONDecodeError:
                pass
        if disable_thinking or self.ai_disable_thinking:
            kwargs = dict(body.get("chat_template_kwargs") or {})
            # Documented knob for the deployed NVIDIA-hosted Nemotron family
            # is enable_thinking (Phase 9C-2 E2 evidence); providers ignoring
            # unknown chat_template_kwargs keys tolerate either spelling, but
            # only enable_thinking actually suppresses reasoning where supported.
            kwargs.setdefault("enable_thinking", False)
            body["chat_template_kwargs"] = kwargs
        return body


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
