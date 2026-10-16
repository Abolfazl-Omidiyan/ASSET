"""LLM client factory (OpenAI-compatible; provider selected via settings)."""

from __future__ import annotations

from functools import lru_cache

from openai import OpenAI

from app.core.config import settings


class AgentError(Exception):
    """Raised when agent execution fails in a way the caller should see."""


class AgentNotConfigured(AgentError):
    """Raised when no API key is configured."""


def is_configured() -> bool:
    return bool(settings.ai_api_key and settings.ai_api_key.strip())


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    """Shared client (keeps the HTTP connection pool warm across requests).

    Constructing a client per call forces a fresh TCP/TLS handshake to the
    provider on every tutor turn; reusing one keeps the socket alive.
    """
    if not is_configured():
        raise AgentNotConfigured(
            "No AI_API_KEY configured. Add it to apps/api/.env to enable agent generation."
        )
    return OpenAI(
        base_url=settings.ai_base_url,
        api_key=settings.ai_api_key,
        timeout=settings.ai_request_timeout_s,
    )
