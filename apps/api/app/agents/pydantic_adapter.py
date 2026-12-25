"""Typed PydanticAI adapter (Batch 1) — additive, configuration-shared.

Design rules:
- **One configuration source.** The model is built from the existing
  `settings.ai_*` values via the same OpenAI-compatible endpoint the legacy
  client uses (`app.agents.providers`). No second provider config, no new
  env vars, no parallel client settings.
- **Fail closed keyless.** Without `AI_API_KEY`, `build_model` raises the
  existing `AgentNotConfigured` (mapped to 503 `agent_unconfigured` at the
  API edge) — identical posture to the current agents.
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

from app.agents.providers import AgentNotConfigured, is_configured
from app.core.config import settings


def build_model(model_name: str | None = None):
    """OpenAI-compatible chat model from existing settings (fail-closed)."""
    if not is_configured():
        raise AgentNotConfigured(
            "No AI_API_KEY configured. Set AI_API_KEY in the server environment "
            "to enable AI generation."
        )
    provider = OpenAIProvider(
        base_url=settings.ai_base_url,
        api_key=settings.ai_api_key,
    )
    return OpenAIChatModel(model_name or settings.ai_model_name, provider=provider)


def build_agent(model=None, model_name: str | None = None, instructions: str = "") -> Agent[None, str]:
    """Tool-free typed agent (output is plain text). ``model`` injection is
    for offline tests (TestModel/FunctionModel); production callers omit it."""
    resolved = model if model is not None else build_model(model_name)
    return Agent(resolved, instructions=instructions or None, output_type=str)


def ask(prompt: str, *, model=None, instructions: str = "") -> str:
    """One-shot typed completion. Raises AgentNotConfigured when keyless."""
    agent = build_agent(model=model, instructions=instructions)
    return agent.run_sync(prompt).output
