"""LLM client factory (OpenAI-compatible; provider selected via settings).

Dual-credential architecture: every provider call is explicitly classified
as the ``studio`` or ``companion`` surface and receives ONLY that surface's
credential. Resolution per surface is ``<surface>_ai_api_key or ai_api_key``
(and likewise for the model name) — a surface NEVER borrows the other
surface's credential, and there is no rotation/fallback between them.
The legacy single-credential configuration therefore keeps working
unchanged when the new variables are unset.
"""

from __future__ import annotations

import hashlib
from typing import Literal

from openai import OpenAI

from app.core.config import settings

Surface = Literal["studio", "companion"]
SURFACES: tuple[str, ...] = ("studio", "companion")


class AgentError(Exception):
    """Raised when agent execution fails in a way the caller should see."""


class AgentNotConfigured(AgentError):
    """Raised when no API key is configured for the requested surface."""


def validate_surface(surface: str) -> Surface:
    if surface not in SURFACES:
        raise ValueError(
            f"Unknown LLM surface {surface!r}; expected one of {SURFACES}."
        )
    return surface  # type: ignore[return-value]


def _clean(value: str) -> str:
    return (value or "").strip()


def resolve_api_key(surface: Surface) -> str:
    """The credential assigned to ``surface`` (legacy shared key as fallback)."""
    validate_surface(surface)
    if surface == "studio":
        return _clean(settings.studio_ai_api_key) or _clean(settings.ai_api_key)
    return _clean(settings.companion_ai_api_key) or _clean(settings.ai_api_key)


def resolve_model_name(surface: Surface) -> str:
    """The default model assigned to ``surface`` (legacy default as fallback)."""
    validate_surface(surface)
    if surface == "studio":
        return _clean(settings.studio_ai_model_name) or settings.ai_model_name
    return _clean(settings.companion_ai_model_name) or settings.ai_model_name


def resolve_credentials(surface: Surface) -> tuple[str, str]:
    """``(api_key, model_name)`` for ``surface``; key may be empty (keyless)."""
    return resolve_api_key(surface), resolve_model_name(surface)


def is_configured(surface: Surface | None = None) -> bool:
    """Per-surface when given; legacy no-arg form = any surface credential."""
    if surface is not None:
        return bool(resolve_api_key(surface))
    return bool(
        resolve_api_key("studio") or resolve_api_key("companion")
    )


# Per-surface client cache. The cache key carries a short in-process
# fingerprint of the resolved credential so a settings change can never
# silently serve a stale-key client; the fingerprint is never logged.
_clients: dict[tuple[str, str, str, float], OpenAI] = {}


def clear_client_cache() -> None:
    _clients.clear()


def get_client(surface: Surface) -> OpenAI:
    """Shared client for ``surface`` (keeps the HTTP connection pool warm).

    Constructing a client per call forces a fresh TCP/TLS handshake to the
    provider on every tutor turn; reusing one per surface keeps the socket
    alive without ever mixing credentials across surfaces.
    """
    api_key, _model = resolve_credentials(surface)
    if not api_key:
        raise AgentNotConfigured(
            f"No API key configured for the {surface} surface. Set "
            f"{surface.upper()}_AI_API_KEY (or the legacy AI_API_KEY) in the "
            "server environment to enable AI generation."
        )
    fingerprint = hashlib.sha256(api_key.encode()).hexdigest()[:12]
    cache_key = (
        surface,
        fingerprint,
        settings.ai_base_url,
        float(settings.ai_request_timeout_s),
    )
    client = _clients.get(cache_key)
    if client is None:
        client = OpenAI(
            base_url=settings.ai_base_url,
            api_key=api_key,
            timeout=settings.ai_request_timeout_s,
        )
        _clients[cache_key] = client
    return client
