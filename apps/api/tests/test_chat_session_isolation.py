"""Phase 6B: AI Companion and AI Studio conversations stay independent.

Regressions:
- The Companion session list and delete endpoint used the same chat tables as
  AI Studio, so Studio conversations could be opened, written into, or even
  deleted from the Companion drawer.
- The buffered agent turn had a fixed 150s kill even though the LLM layer may
  legitimately run several bounded attempts.
"""

from __future__ import annotations

import time

import httpx
import pytest

from app.agents import llm
from app.api.v1.routers.chat import _ping_keepalive
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.chat import ChatHistory
from app.models.studio_project import StudioProject
from app.services import chat_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _studio_project_with_chat(client, token: str) -> dict:
    created = await client.post(
        f"{API}/studio/projects", headers=_headers(token), json={"title": "Isolation project"}
    )
    assert created.status_code == 201, created.text
    project = created.json()
    with SessionLocal() as db:
        chat_service.add_message(
            db, project["owner_id"], project["chat_session_id"], "user", "studio message"
        )
        chat_service.add_message(
            db, project["owner_id"], "companion_session", "user", "companion message"
        )
    return project


async def test_studio_sessions_are_hidden_from_companion_list(client, teacher_token):
    project = await _studio_project_with_chat(client, teacher_token)
    res = await client.get(f"{API}/chat/sessions", headers=_headers(teacher_token))
    assert res.status_code == 200
    ids = [row["session_id"] for row in res.json()]
    assert project["chat_session_id"] not in ids
    assert "companion_session" in ids


async def test_companion_cannot_delete_a_studio_conversation(client, teacher_token):
    project = await _studio_project_with_chat(client, teacher_token)
    session_id = project["chat_session_id"]

    res = await client.delete(f"{API}/chat/sessions/{session_id}", headers=_headers(teacher_token))
    assert res.status_code == 409, res.text

    with SessionLocal() as db:
        remaining = (
            db.query(ChatHistory).filter(ChatHistory.session_id == session_id).count()
        )
        assert remaining >= 1
        assert db.get(StudioProject, project["id"]) is not None
    messages = await client.get(
        f"{API}/studio/projects/{project['id']}/messages", headers=_headers(teacher_token)
    )
    assert messages.status_code == 200
    assert any(row["text"] == "studio message" for row in messages.json())


async def test_companion_endpoints_cannot_write_into_a_studio_conversation(
    client, teacher_token
):
    project = await _studio_project_with_chat(client, teacher_token)
    session_id = project["chat_session_id"]

    posted = await client.post(
        f"{API}/chat/messages",
        headers=_headers(teacher_token),
        json={"text": "hijack", "session_id": session_id},
    )
    assert posted.status_code == 409, posted.text

    streamed = await client.post(
        f"{API}/chat/stream",
        headers=_headers(teacher_token),
        json={"text": "hijack", "session_id": session_id},
    )
    assert streamed.status_code == 409, streamed.text

    with SessionLocal() as db:
        rows = (
            db.query(ChatHistory)
            .filter(ChatHistory.session_id == session_id)
            .all()
        )
        assert [row.text for row in rows] == ["studio message"]


async def test_plain_companion_session_still_deletes(client, teacher_token):
    await _studio_project_with_chat(client, teacher_token)
    res = await client.delete(
        f"{API}/chat/sessions/companion_session", headers=_headers(teacher_token)
    )
    assert res.status_code == 204, res.text
    with SessionLocal() as db:
        assert (
            db.query(ChatHistory)
            .filter(ChatHistory.session_id == "companion_session")
            .count()
            == 0
        )


def test_complete_json_stops_when_turn_cancelled(monkeypatch):
    called: list[int] = []
    monkeypatch.setattr(llm, "complete", lambda *a, **k: called.append(1))
    control = llm.TurnControl(deadline_s=60)
    control.cancelled.set()
    llm.bind_turn_control(control)
    try:
        with pytest.raises(llm.AgentError, match="cancelled"):
            llm.complete_json("system", "user", surface="companion")
    finally:
        llm.bind_turn_control(None)
    assert called == []


def test_complete_json_respects_remaining_deadline(monkeypatch):
    calls: list[int] = []
    sleeps: list[float] = []
    request = httpx.Request("POST", "https://provider.example/v1/chat/completions")
    error = httpx.HTTPStatusError(
        "503", request=request, response=httpx.Response(503, request=request)
    )

    def provider(*args, **kwargs):
        calls.append(1)
        raise error

    clock = {"now": 1000.0}
    monkeypatch.setattr(llm.time, "monotonic", lambda: clock["now"])

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock["now"] += seconds

    monkeypatch.setattr(llm, "complete", provider)
    monkeypatch.setattr(llm.time, "sleep", fake_sleep)
    control = llm.TurnControl(deadline_s=0.05)
    llm.bind_turn_control(control)
    try:
        with pytest.raises(llm.AgentError):
            llm.complete_json("system", "user", surface="companion")
    finally:
        llm.bind_turn_control(None)
    # The retry sleep is clamped to the remaining deadline and no further
    # provider attempt starts once the deadline is exhausted.
    assert len(calls) == 1
    assert sleeps and sleeps[0] <= 0.05


def test_ping_keepalive_cancels_worker_control_on_close(monkeypatch):
    created: list[llm.TurnControl] = []

    class RecordingControl(llm.TurnControl):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(llm, "TurnControl", RecordingControl)
    generator = _ping_keepalive(lambda: time.sleep(0.5), heartbeat_s=0.05, dead_s=5)
    assert next(generator) is None  # one ping while the worker sleeps
    generator.close()  # simulates client disconnect
    assert created and created[0].cancelled.is_set()


def test_agent_turn_deadline_covers_bounded_provider_attempts():
    # Regression guard: a fixed 150s kill is below the LLM layer's worst case
    # (attempts x read timeout + backoff), which produced false timeouts.
    worst_case_s = (
        (settings.agent_max_retries + 1) * settings.ai_stream_read_timeout_s
        + settings.agent_retry_backoff_s * settings.agent_max_retries * 2
    )
    assert settings.agent_turn_deadline_s >= max(worst_case_s, 300)
