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
- **No tools.** Agents built here register **no** tools: no shell, no
  filesystem, no database, no network beyond the model call itself. Tool
  execution stays with the existing bounded loops (orchestrator/builder),
  whose ownership/publishing checks remain in backend code.
- **Not yet wired into request paths.** Existing orchestrator/chat/builder
  flows are unchanged; this adapter is the typed entry point future callers
  adopt deliberately (offline-tested with TestModel/FunctionModel).
"""

from __future__ import annotations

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
