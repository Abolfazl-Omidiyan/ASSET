"""Phase 6C: deterministic Companion routing (simple / conversational / agent)."""

from __future__ import annotations

import pytest

from app.agents import chat_router, llm, orchestrator, planner
from app.api.v1.routers import chat as chat_router_module
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.chat import ChatHistory
from app.models.user import User
from app.services import chat_service, memory_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize(
    "text",
    ["hi", "Hello!", "thanks so much", "How are you doing?", "good morning", "ok cool"],
)
def test_pleasantries_route_to_simple(text):
    assert chat_router.classify_turn(text) == chat_router.SIMPLE


@pytest.mark.parametrize(
    "text",
    ["make a quiz", "explain past perfect", "write a lesson plan", "hi, make me a game"],
)
def test_short_tasks_are_never_simple(text):
    assert chat_router.classify_turn(text) != chat_router.SIMPLE


def test_skill_and_attachment_force_agent_route():
    assert chat_router.classify_turn("hi", has_skill=True) == chat_router.AGENT
    assert chat_router.classify_turn("hi", has_attachment=True) == chat_router.AGENT
    assert chat_router.classify_turn("tell me about travel") == chat_router.CONVERSATIONAL


def test_routing_costs_no_model_call(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("routing must not call the model")

    monkeypatch.setattr(llm, "complete", boom)
    monkeypatch.setattr(llm, "stream", boom)
    assert chat_router.classify_turn("hi") == chat_router.SIMPLE
    assert chat_router.classify_turn("explain this") == chat_router.CONVERSATIONAL


async def test_greeting_uses_light_path_without_memory_or_directive(
    client, teacher_token, monkeypatch
):
    captured: dict = {}

    def fake_stream(system_prompt, user_prompt, **kwargs):
        captured["system_prompt"] = system_prompt
        captured["model"] = kwargs.get("model")
        captured["disable_thinking"] = kwargs.get("disable_thinking")
        captured["max_tokens"] = kwargs.get("max_tokens")
        yield "Hello! "
        yield "Ready to practise?"

    def must_not_run(label):
        def boom(*args, **kwargs):
            raise AssertionError(f"{label} must not run for a greeting")

        return boom

    # Long history: only the recent window may reach the prompt.
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        for i in range(12):
            chat_service.add_message(db, owner.id, "router-simple", "user", f"history {i}")

    monkeypatch.setattr(chat_router_module, "is_configured", lambda *args, **kwargs: True)
    monkeypatch.setattr(llm, "stream", fake_stream)
    monkeypatch.setattr(orchestrator, "stream_tutor_reply", must_not_run("full tutor path"))
    monkeypatch.setattr(orchestrator, "build_module", must_not_run("generation pipeline"))
    monkeypatch.setattr(planner, "plan", must_not_run("planner"))
    monkeypatch.setattr(
        memory_service, "render_context", must_not_run("memory retrieval")
    )
    monkeypatch.setattr(
        chat_router_module, "_quiz_directive", must_not_run("quiz directive")
    )

    res = await client.post(
        f"{API}/chat/stream",
        headers=_headers(teacher_token),
        json={"text": "hi", "session_id": "router-simple"},
    )
    assert res.status_code == 200, res.text
    assert 'event: delta\ndata: {"text": "Hello! "}' in res.text
    assert 'event: delta\ndata: {"text": "Ready to practise?"}' in res.text
    assert "event: done" in res.text

    # Configured tutor model, compact prompt, only the last few turns.
    assert captured["model"] == settings.tutor_model
    assert captured["disable_thinking"] is True
    assert captured["max_tokens"] == settings.quick_reply_max_tokens
    system_prompt = captured["system_prompt"]
    assert len(system_prompt) < 1000
    assert "history 11" in system_prompt
    assert "history 7" not in system_prompt

    with SessionLocal() as db:
        rows = (
            db.query(ChatHistory)
            .filter(ChatHistory.session_id == "router-simple")
            .order_by(ChatHistory.id)
            .all()
        )
        # 12 seeded + this turn's user and agent messages, in order.
        assert [r.sender for r in rows[-2:]] == ["user", "agent"]
        assert rows[-1].text == "Hello! Ready to practise?"
        for row in rows:
            db.delete(row)
        db.commit()


async def test_complex_request_keeps_agent_path(client, teacher_token, monkeypatch):
    used = {"structured": 0, "simple": 0}

    def fake_structured(**kwargs):
        used["structured"] += 1
        return (
            orchestrator.AgentPayload(
                title="Quiz", text_response="Here is a quiz", questions=[]
            ),
            {"prompt_tokens": 1, "completion_tokens": 1, "attempts": 1},
        )

    monkeypatch.setattr(chat_router_module, "is_configured", lambda *args, **kwargs: True)
    monkeypatch.setattr(orchestrator, "structured_turn", fake_structured)
    monkeypatch.setattr(
        orchestrator,
        "stream_simple_reply",
        lambda **_: used.__setitem__("simple", used["simple"] + 1) or iter(["never"]),
    )

    res = await client.post(
        f"{API}/chat/stream",
        headers=_headers(teacher_token),
        json={"text": "make a quiz about travel words", "session_id": "router-agent"},
    )
    assert res.status_code == 200, res.text
    assert used["structured"] == 1
    assert used["simple"] == 0
    assert 'event: delta\ndata: {"text": "Here is a quiz"}' in res.text
    assert "event: done" in res.text
    with SessionLocal() as db:
        for row in db.query(ChatHistory).filter(ChatHistory.session_id == "router-agent"):
            db.delete(row)
        db.commit()
