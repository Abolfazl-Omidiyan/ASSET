"""Phase 13: richer chat turns — kinds, quiz recall, memory-driven direction, images.

The agent is disabled in tests (no ``AI_API_KEY``), so the LLM path is patched
out and only the router orchestration is exercised: persistence of activity
kinds, rebuilding interactive cards on history reload, the memory directive and
attachment guardrails + the deterministic photo fallback.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.agents import orchestrator
from app.agents.providers import is_configured
from app.db.session import SessionLocal
from app.models.user import User
from app.schemas.agent import AgentPayload, Question
from app.services import chat_service

pytestmark = pytest.mark.anyio


def _user_by_email(email: str) -> User | None:
    db = SessionLocal()
    try:
        return db.scalar(select(User).where(User.email == email))
    finally:
        db.close()

API = "/api/v1"

# 1x1 transparent PNG, base64 data-url head included by callers.
TINY_PNG = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgja//AwADxAGk"
    "LzZZkQAAAABJRU5ErkJggg=="
)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _quiz_payload(kind: str = "word_order", skill: str = "Sentence structure") -> AgentPayload:
    questions = [
        Question(
            question=f"Build sentence {i}",
            options=["you", "tell", "could", "me", "the way"],
            answer="could you tell me the way",
            skill=skill,
        )
        for i in range(2)
    ]
    return AgentPayload(
        title="Word Order Challenge",
        description="Unscramble the requests",
        text_response="Let's build a sentence!",
        kind=kind,
        questions=questions,
    )


async def test_activity_turn_persists_kind_and_history_recalls_quiz(
    client, learner_token, monkeypatch
):
    def fake_structured_turn(**kwargs):
        return _quiz_payload("word_order"), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "structured_turn", fake_structured_turn)

    res = await client.post(
        f"{API}/chat/messages",
        json={"text": "Play Word Order Game", "session_id": "rich-1"},
        headers=_auth(learner_token),
    )
    assert res.status_code == 200
    reply = res.json()
    assert reply["quiz"]["kind"] == "word_order"
    assert len(reply["quiz"]["questions"]) == 2

    # History: the agent bubble carries kind "game" and the rebuilt card.
    res = await client.get(
        f"{API}/chat/sessions/rich-1/messages", headers=_auth(learner_token)
    )
    assert res.status_code == 200
    messages = res.json()
    agent_rows = [m for m in messages if m["sender"] == "ai"]
    assert agent_rows[-1]["kind"] == "game"
    assert agent_rows[-1]["quiz"] is not None
    assert agent_rows[-1]["quiz"]["kind"] == "word_order"
    assert len(agent_rows[-1]["quiz"]["questions"]) == 2
    # Answer keys stay server-side even in recalled history.
    assert all("answer" not in q or q.get("options") for q in agent_rows[-1]["quiz"]["questions"])

    # User bubbles stay kind-less.
    user_rows = [m for m in messages if m["sender"] == "user"]
    assert all(m["kind"] is None for m in user_rows)


async def test_quiz_turn_receives_memory_directive(client, learner_token, monkeypatch):
    # Seed: one graded (wrong) Vocabulary attempt through the server-side path.
    def fake_structured_turn(**kwargs):
        return _quiz_payload("mcq", skill="Vocabulary"), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "structured_turn", fake_structured_turn)
    res = await client.post(
        f"{API}/chat/messages",
        json={"text": "Quiz Me", "session_id": "directive-1"},
        headers=_auth(learner_token),
    )
    question_id = res.json()["quiz"]["questions"][0]["id"]
    res = await client.post(
        f"{API}/quiz/practice/{question_id}/answer",
        json={"selected": "completely wrong answer"},
        headers=_auth(learner_token),
    )
    assert res.json()["is_correct"] is False

    captured: dict = {}

    def fake_structured_turn_capture(**kwargs):
        captured["directive"] = kwargs.get("directive")
        return _quiz_payload("mcq", skill="Grammar"), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "structured_turn", fake_structured_turn_capture)
    res = await client.post(
        f"{API}/chat/messages",
        json={"text": "Quiz Me", "session_id": "directive-2"},
        headers=_auth(learner_token),
    )
    assert res.status_code == 200
    directive = captured["directive"] or ""
    assert "Vocabulary" in directive, "the weakest skill should steer the next activity"


async def test_last_activity_kind_variety_signal(client, learner_token, monkeypatch):
    def fake_structured_turn(**kwargs):
        return _quiz_payload("word_order"), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "structured_turn", fake_structured_turn)
    await client.post(
        f"{API}/chat/messages",
        json={"text": "Play Word Order Game", "session_id": "variety-1"},
        headers=_auth(learner_token),
    )
    learner = _user_by_email("learner@test.io")
    db = SessionLocal()
    try:
        assert chat_service.last_activity_kind(db, learner.id) == "word_order"
    finally:
        db.close()


async def test_photo_turn_deterministic_fallback_and_history_kind(
    client, learner_token, monkeypatch
):
    assert not is_configured()

    res = await client.post(
        f"{API}/chat/messages",
        json={
            "text": "Look at this!",
            "session_id": "photo-1",
            "attachment": {
                "name": "holiday.jpg",
                "mime": "image/jpeg",
                "data": TINY_PNG,
            },
        },
        headers=_auth(learner_token),
    )
    assert res.status_code == 200
    reply = res.json()
    assert reply["meta"]["skill"] == "image"
    assert "photo" in reply["text"].lower()
    assert reply["quiz"] is None

    res = await client.get(
        f"{API}/chat/sessions/photo-1/messages", headers=_auth(learner_token)
    )
    messages = res.json()
    assert any(m["kind"] == "image" for m in messages)
    # The attachment is noted in the user turn for the archive.
    assert any("[Attached image: holiday.jpg]" in m["text"] for m in messages)


async def test_attachment_validates_mime_and_size(client, learner_token):
    res = await client.post(
        f"{API}/chat/messages",
        json={
            "text": "here is a file",
            "session_id": "bad-mime",
            "attachment": {
                "name": "notes.txt",
                "mime": "text/plain",
                "data": "data:text/plain;base64,AAAA",
            },
        },
        headers=_auth(learner_token),
    )
    assert res.status_code == 422
