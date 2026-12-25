"""Regression tests for the reasoning-model JSON failures (Agent Studio bug).

Reported symptoms:
- "ValueError: Generated content contained no questions; treating as failure."
- "Analysis failed." on the Requirements agent.

Both came from a reasoning model spending the whole completion budget on hidden
reasoning: `finish_reason=length`, empty content, unparseable JSON, zero
questions. The fixes are (a) honour the operator-wide AI_DISABLE_THINKING
switch everywhere and (b) retry unparseable JSON with thinking disabled.
"""
from __future__ import annotations

import json
from unittest.mock import patch

from app.agents.llm import complete_json
from app.core.config import settings

_QUIZ_JSON = json.dumps(
    {
        "title": "IELTS Task 1 Vocabulary",
        "description": "Graph words",
        "text_response": "body",
        "questions": [
            {
                "id": 1,
                "question": "Which verb means a sharp rise?",
                "options": ["soar", "dip", "level off", "plateau"],
                "answer": "soar",
                "explanation": "Soar = rise quickly.",
            }
        ],
        "artifact": {"type": "quiz", "title": "IELTS Task 1 Vocabulary", "questions": []},
    }
)


def test_operator_flag_disables_thinking_globally(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ai_extra_body", "", raising=False)
    monkeypatch.setattr(settings, "ai_disable_thinking", True, raising=False)
    body = settings.llm_extra_body()
    assert body.get("chat_template_kwargs", {}).get("enable_thinking") is False


def test_llm_extra_body_without_flag_is_empty(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ai_extra_body", "", raising=False)
    monkeypatch.setattr(settings, "ai_disable_thinking", False, raising=False)
    assert settings.llm_extra_body() == {}


def test_complete_json_retries_unparseable_output_without_thinking() -> None:
    calls: list[bool] = []

    def fake_complete(system, user, *, temperature=0.6, max_tokens=1500, model=None, disable_thinking=False, **_):
        calls.append(disable_thinking)
        # First attempt: reasoning-only prose (the real provider failure mode).
        if len(calls) == 1:
            return "The user wants a quiz. Let me think about the questions...", 10, 2000
        return _QUIZ_JSON, 10, 500

    with patch("app.agents.llm.complete", side_effect=fake_complete), patch(
        "app.agents.llm.time.sleep"
    ):
        result = complete_json("system", "user", surface="studio", max_tokens=2000, retries=1)

    assert result.raw_ok is True
    assert len(result.data["questions"]) == 1
    assert result.attempts == 2
    assert calls == [False, True], "retry must reclaim the budget from hidden reasoning"


def test_complete_json_returns_last_unparseable_result_after_retries() -> None:
    def fake_complete(*_args, **_kwargs):
        return "still not json", 10, 100

    with patch("app.agents.llm.complete", side_effect=fake_complete), patch(
        "app.agents.llm.time.sleep"
    ):
        result = complete_json("system", "user", surface="studio", retries=1)

    # Callers (planner/analyzer) rely on this to fall back deterministically.
    assert result.raw_ok is False
    assert result.data.get("_parse_error") is True
