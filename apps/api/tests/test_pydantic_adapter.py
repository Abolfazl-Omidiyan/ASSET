"""Batch 1: PydanticAI adapter — offline tests only (TestModel/FunctionModel).

No provider is contacted and no API key is required; the keyless path must
fail closed with the existing AgentNotConfigured signal.
"""

from __future__ import annotations

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from app.agents.providers import AgentNotConfigured
from app.agents.pydantic_adapter import ask, build_agent, build_model
from app.core.config import settings


def _pong_model(messages, info):
    return ModelResponse(parts=[TextPart("pong")])


def test_ask_with_function_model_offline():
    assert ask("ping", surface="studio", model=FunctionModel(_pong_model)) == "pong"


def test_ask_with_test_model_offline_returns_text():
    out = ask("say hello", surface="companion", model=TestModel())
    assert isinstance(out, str) and out.strip()


def test_build_agent_registers_no_tools():
    agent = build_agent(surface="studio", model=TestModel())
    # Tool-free by construction: no tools were registered on the agent
    # (pinned pydantic-ai 2.84 internals; FunctionModel tests above also
    # exercise the no-tool run path end to end).
    assert agent._function_toolset.tools == {}


def test_keyless_build_model_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "ai_api_key", "")
    monkeypatch.setattr(settings, "studio_ai_api_key", "")
    monkeypatch.setattr(settings, "companion_ai_api_key", "")
    with pytest.raises(AgentNotConfigured):
        build_model(surface="studio")
    with pytest.raises(AgentNotConfigured):
        build_model(surface="companion")
    with pytest.raises(AgentNotConfigured):
        ask("hello", surface="studio")
