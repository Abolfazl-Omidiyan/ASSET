"""Typed PydanticAI adapter — additive, configuration-shared, surface-explicit.

Design rules:
- **One configuration source.** The model is built resolved per surface from
  the existing settings (`app.agents.providers.resolve_credentials`): each
  surface uses only its own credential (``<SURFACE>_AI_API_KEY`` falling back
  to legacy ``AI_API_KEY``) on the shared ``AI_BASE_URL`` endpoint. No second
  provider config and no cross-surface borrowing.
- **Explicit surface.** Every entry point requires ``surface="studio"`` or
  ``surface="companion"`` — there is no silent default credential.
- **Fail closed keyless.** Without a credential for the requested surface,
  `build_model` raises the existing `AgentNotConfigured` (mapped to 503
  `agent_unconfigured` at the API edge) — identical posture to the legacy
  agents, and a keyless/misconfigured companion surface never falls back to
  the studio credential (and vice versa).
- **Tool-free by default.** `build_agent`/`ask` register **no** tools: no
  shell, no filesystem, no database, no network beyond the model call
  itself. Tool-enabled agents exist only via `build_tool_agent`, where the
  caller supplies typed tool functions whose execution stays in existing
  backend code (e.g. the Studio builder's validated `_apply_tool` path) —
  this adapter never grants tool functions new capabilities.
- **Studio builder wiring.** The builder's `pydantic_ai` transport uses
  `build_async_openai_client` + `build_tool_agent`: a dedicated
  `AsyncOpenAI` client (never the synchronous cached client) handed to
  `OpenAIProvider(openai_client=...)`, owned by the caller and closed on
  the same event loop. Existing orchestrator/chat flows are unchanged.
"""

from __future__ import annotations

from openai import AsyncOpenAI
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from app.agents.providers import AgentNotConfigured, Surface, resolve_credentials
from app.core.config import settings


def build_model(*, surface: Surface, model_name: str | None = None):
    """OpenAI-compatible chat model for ``surface`` only (fail-closed)."""
    api_key, resolved_model = resolve_credentials(surface)
    if not api_key:
        raise AgentNotConfigured(
            f"No API key configured for the {surface} surface. Set "
            f"{surface.upper()}_AI_API_KEY (or the legacy AI_API_KEY) in the "
            "server environment to enable AI generation."
        )
    provider = OpenAIProvider(
        base_url=settings.ai_base_url,
        api_key=api_key,
    )
    return OpenAIChatModel(model_name or resolved_model, provider=provider)


def build_agent(
    *, surface: Surface, model=None, model_name: str | None = None, instructions: str = ""
) -> Agent[None, str]:
    """Tool-free typed agent (output is plain text). ``model`` injection is
    for offline tests (TestModel/FunctionModel); production callers omit it
    and must still pass their ``surface`` explicitly."""
    resolved = (
        model
        if model is not None
        else build_model(surface=surface, model_name=model_name)
    )
    return Agent(resolved, instructions=instructions or None, output_type=str)


def ask(prompt: str, *, surface: Surface, model=None, instructions: str = "") -> str:
    """One-shot typed completion. Raises AgentNotConfigured when keyless
    for ``surface``."""
    agent = build_agent(surface=surface, model=model, instructions=instructions)
    return agent.run_sync(prompt).output


def _not_configured(surface: Surface) -> AgentNotConfigured:
    return AgentNotConfigured(
        f"No API key configured for the {surface} surface. Set "
        f"{surface.upper()}_AI_API_KEY (or the legacy AI_API_KEY) in the "
        "server environment to enable AI generation."
    )


def build_async_openai_client(*, surface: Surface) -> AsyncOpenAI:
    """Dedicated async client for ``surface`` (fail-closed when keyless).

    Studio-builder callers own the returned client: pass it to
    `build_tool_agent(openai_client=...)` and `await client.close()` on the
    same event loop that runs the agent. Never the synchronous cached
    client from `app.agents.providers.get_client`.
    """
    api_key, _resolved_model = resolve_credentials(surface)
    if not api_key:
        raise _not_configured(surface)
    return AsyncOpenAI(
        base_url=settings.ai_base_url,
        api_key=api_key,
        timeout=settings.ai_request_timeout_s,
    )


def build_async_model(
    *,
    surface: Surface,
    model_name: str | None = None,
    openai_client: AsyncOpenAI | None = None,
) -> OpenAIChatModel:
    """Async-lifecycle OpenAI chat model for ``surface`` only.

    With ``openai_client`` (the Studio builder path) the provider wraps
    that exact client; without one, a fresh provider is built from the
    surface's resolved credentials (still fail-closed keyless).
    """
    api_key, resolved_model = resolve_credentials(surface)
    if openai_client is None:
        if not api_key:
            raise _not_configured(surface)
        provider = OpenAIProvider(
            base_url=settings.ai_base_url,
            api_key=api_key,
        )
    else:
        provider = OpenAIProvider(openai_client=openai_client)
    return OpenAIChatModel(model_name or resolved_model, provider=provider)


def build_tool_agent(
    *,
    surface: Surface,
    model=None,
    model_name: str | None = None,
    openai_client: AsyncOpenAI | None = None,
    tools=None,
    deps_type=None,
    instructions: str = "",
    output_type=str,
    model_settings=None,
) -> Agent:
    """Typed tool-enabled agent for ``surface``.

    ``tools`` are caller-supplied `pydantic_ai.Tool` objects whose
    functions execute in existing backend code; this adapter adds no tool
    capabilities of its own. ``model`` injection (TestModel/FunctionModel)
    is for offline tests and bypasses client construction entirely;
    production callers omit it and pass their owned ``openai_client``.
    """
    resolved = model
    if resolved is None:
        resolved = build_async_model(
            surface=surface, model_name=model_name, openai_client=openai_client
        )
    kwargs: dict = {
        "instructions": instructions or None,
        "output_type": output_type,
    }
    if model_settings is not None:
        kwargs["model_settings"] = model_settings
    if tools:
        kwargs["tools"] = list(tools)
    if deps_type is not None:
        kwargs["deps_type"] = deps_type
    return Agent(resolved, **kwargs)
