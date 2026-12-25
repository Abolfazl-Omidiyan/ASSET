"""Dual NVIDIA credential architecture — resolution, isolation, call sites.

Uses dummy test keys only (never real secrets). No provider is contacted:
client construction is offline, and LLM call sites are captured with fakes.
"""

from __future__ import annotations

import pytest

from app.agents import providers
from app.agents.providers import (
    AgentNotConfigured,
    get_client,
    is_configured,
    resolve_api_key,
    resolve_credentials,
    resolve_model_name,
    validate_surface,
)
from app.core.config import settings

LEGACY_KEY = "sk-legacy-test"
STUDIO_KEY = "sk-studio-test"
COMPANION_KEY = "sk-companion-test"


@pytest.fixture(autouse=True)
def _clean_credentials(monkeypatch):
    for name in (
        "ai_api_key",
        "studio_ai_api_key",
        "companion_ai_api_key",
        "studio_ai_model_name",
        "companion_ai_model_name",
    ):
        monkeypatch.setattr(settings, name, "")
    providers.clear_client_cache()
    yield
    providers.clear_client_cache()


def _set(monkeypatch, **overrides):
    for name, value in overrides.items():
        monkeypatch.setattr(settings, name, value)


# --- Resolution matrix -------------------------------------------------------


def test_legacy_only_configuration_serves_both_surfaces(monkeypatch):
    _set(monkeypatch, ai_api_key=LEGACY_KEY, ai_model_name="legacy/model")
    assert resolve_api_key("studio") == LEGACY_KEY
    assert resolve_api_key("companion") == LEGACY_KEY
    assert resolve_model_name("studio") == "legacy/model"
    assert resolve_model_name("companion") == "legacy/model"
    assert is_configured("studio") and is_configured("companion")
    assert is_configured()  # legacy no-arg semantics for /health


def test_both_new_credentials_override_legacy_without_borrowing(monkeypatch):
    _set(
        monkeypatch,
        ai_api_key=LEGACY_KEY,
        studio_ai_api_key=STUDIO_KEY,
        companion_ai_api_key=COMPANION_KEY,
        studio_ai_model_name="studio/model",
        companion_ai_model_name="companion/model",
    )
    assert resolve_credentials("studio") == (STUDIO_KEY, "studio/model")
    assert resolve_credentials("companion") == (COMPANION_KEY, "companion/model")
    assert get_client("studio").api_key == STUDIO_KEY
    assert get_client("companion").api_key == COMPANION_KEY


def test_only_studio_credential_leaves_companion_keyless(monkeypatch):
    _set(monkeypatch, studio_ai_api_key=STUDIO_KEY)
    assert is_configured("studio") is True
    assert is_configured("companion") is False
    assert get_client("studio").api_key == STUDIO_KEY
    with pytest.raises(AgentNotConfigured):
        get_client("companion")


def test_only_companion_credential_leaves_studio_keyless(monkeypatch):
    _set(monkeypatch, companion_ai_api_key=COMPANION_KEY)
    assert is_configured("companion") is True
    assert is_configured("studio") is False
    assert get_client("companion").api_key == COMPANION_KEY
    with pytest.raises(AgentNotConfigured):
        get_client("studio")


def test_no_credentials_configured_fails_closed_both_surfaces(monkeypatch):
    assert is_configured("studio") is False
    assert is_configured("companion") is False
    with pytest.raises(AgentNotConfigured):
        get_client("studio")
    with pytest.raises(AgentNotConfigured):
        get_client("companion")


def test_model_only_overrides_do_not_leak_across_surfaces(monkeypatch):
    _set(
        monkeypatch,
        ai_api_key=LEGACY_KEY,
        ai_model_name="legacy/model",
        studio_ai_model_name="studio/model",
    )
    assert resolve_model_name("studio") == "studio/model"
    assert resolve_model_name("companion") == "legacy/model"


def test_unknown_surface_is_rejected_loudly():
    # Deliberately invalid value at runtime (type checker would catch statically).
    with pytest.raises(ValueError):
        validate_surface("admin")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        resolve_api_key("admin")  # type: ignore[arg-type]


# --- Client cache separation ---------------------------------------------------


def test_client_cache_is_separated_per_surface_and_credential(monkeypatch):
    _set(
        monkeypatch,
        ai_api_key=LEGACY_KEY,
        studio_ai_api_key=STUDIO_KEY,
        companion_ai_api_key=COMPANION_KEY,
    )
    studio_a = get_client("studio")
    studio_b = get_client("studio")
    companion = get_client("companion")
    assert studio_a is studio_b  # pooled per surface
    assert companion is not studio_a  # never the same client object
    assert studio_a.api_key == STUDIO_KEY
    assert companion.api_key == COMPANION_KEY

    # Rotating a credential (env change) must not serve the stale client.
    _set(monkeypatch, studio_ai_api_key="sk-studio-rotated-test")
    rotated = get_client("studio")
    assert rotated is not studio_a
    assert rotated.api_key == "sk-studio-rotated-test"


# --- Hybrid call-site classification (captured, no provider contacted) --------


def test_studio_pipeline_call_sites_classify_as_studio(monkeypatch):
    from app.agents import planner
    from app.agents.llm import LLMResult

    seen: list[str] = []

    def fake_complete_json(system, user, **kwargs):
        seen.append(kwargs.get("surface"))
        return LLMResult(data={}, prompt_tokens=1, completion_tokens=1)

    monkeypatch.setattr(planner, "complete_json", fake_complete_json)
    planner.plan(prompt="p", level="B1", module_type="quiz")
    assert seen == ["studio"]


def test_word_order_judge_classifies_as_companion(monkeypatch):
    from app.agents import judge
    from app.agents.llm import LLMResult

    seen: list[str] = []

    def fake_complete_json(system, user, **kwargs):
        seen.append(kwargs.get("surface"))
        return LLMResult(data={"valid": True, "reason": "ok"})

    monkeypatch.setattr(judge, "complete_json", fake_complete_json)
    accepted, _reason = judge.judge_word_order(
        sentence="Hello world.", reference="Hello world"
    )
    assert accepted is True
    assert seen == ["companion"]


def test_builder_default_transport_uses_studio_surface(monkeypatch):
    from types import SimpleNamespace

    from app.services.builder.agent import BuilderAgent

    seen: dict[str, object] = {}

    def fake_get_client(surface):
        seen["client_surface"] = surface
        return object()

    def fake_chat(client, *, surface, **kwargs):
        seen["chat_surface"] = surface
        seen["model"] = kwargs.get("model")
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="done", tool_calls=None)
                )
            ],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=2),
        )

    monkeypatch.setattr(providers, "get_client", fake_get_client)
    monkeypatch.setattr("app.agents.llm._chat_completions", fake_chat)
    loop = BuilderAgent.__new__(BuilderAgent)
    out = loop._default_complete([{"role": "user", "content": "x"}], [])
    assert out["content"] == "done"
    assert seen["client_surface"] == "studio"
    assert seen["chat_surface"] == "studio"


def test_tutor_stream_classifies_as_companion(monkeypatch):
    from app.agents import orchestrator

    seen: list[str] = []

    def fake_stream(system, user, **kwargs):
        seen.append(kwargs.get("surface"))
        yield "hi"

    monkeypatch.setattr("app.agents.llm.stream", fake_stream)
    out = "".join(
        orchestrator.stream_tutor_reply(
            prompt="hi", level="B1", name="N", goals="", interests=""
        )
    )
    assert out == "hi"
    assert seen == ["companion"]
