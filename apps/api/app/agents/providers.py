"""LLM client factory (OpenAI-compatible; provider selected via settings)."""

from __future__ import annotations

from openai import OpenAI

from app.core.config import settings


class AgentError(Exception):
    """Raised when agent execution fails in a way the caller should see."""


class AgentNotConfigured(AgentError):
    """Raised when no API key is configured."""


def is_configured() -> bool:
    return bool(settings.ai_api_key and settings.ai_api_key.strip())


def get_client() -> OpenAI:
    if not is_configured():
        raise AgentNotConfigured(
            "No AI_API_KEY configured. Add it to apps/api/.env to enable agent generation."
        )
    return OpenAI(
        base_url=settings.ai_base_url,
        api_key=settings.ai_api_key,
        timeout=settings.ai_request_timeout_s,
    )
