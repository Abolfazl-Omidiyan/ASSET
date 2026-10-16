"""Phase 7C — data export, account erasure and retention purge."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.audit import AuditLog
from app.models.chat import ChatHistory
from app.models.observability import AgentRun
from app.models.user import User

API = "/api/v1"
pytestmark = pytest.mark.anyio


async def _signup_and_login(
    client: httpx.AsyncClient, email: str, role: str = "learner"
) -> str:
    await client.post(
        f"{API}/auth/signup",
        json={"name": "Data User", "email": email, "password": "password123", "role": role},
    )
    res = await client.post(
        f"{API}/auth/login", json={"email": email, "password": "password123"}
    )
    return res.json()["tokens"]["access_token"]


def _uid(email: str) -> int:
    db = SessionLocal()
    try:
        return int(db.scalar(select(User.id).where(User.email == email)))
    finally:
        db.close()


def _seed_chat(uid: int, text: str = "hello", when: datetime | None = None) -> None:
    db = SessionLocal()
    try:
        row = ChatHistory(learner_id=uid, session_id="s1", sender="user", text=text)
        if when is not None:
            row.created_at = when
        db.add(row)
        db.commit()
    finally:
        db.close()


def _seed_agent_run(uid: int, when: datetime | None = None) -> int:
    db = SessionLocal()
    try:
        row = AgentRun(user_id=uid, flow="agent", step="plan", agent="planner")
        if when is not None:
            row.created_at = when
        db.add(row)
        db.commit()
        return row.id
    finally:
        db.close()


async def test_export_returns_full_profile(client):
    email = "export-me@example.com"
    token = await _signup_and_login(client, email)
    uid = _uid(email)
    _seed_chat(uid, "exported message")

    res = await client.get(
        f"{API}/users/me/export", headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["export_schema_version"] == 1
    assert body["profile"]["email"] == email
    assert any(c["text"] == "exported message" for c in body["chat_history"])
    # The export itself is recorded in the audit trail.
    db = SessionLocal()
    try:
        actions = db.scalars(select(AuditLog.action).where(AuditLog.actor_id == uid)).all()
    finally:
        db.close()
    assert "user.exported" in actions


async def test_erase_removes_personal_data_and_anonymizes_runs(client):
    email = "erase-me@example.com"
    token = await _signup_and_login(client, email)
    uid = _uid(email)
    _seed_chat(uid, "to be erased")
    run_id = _seed_agent_run(uid)

    res = await client.delete(
        f"{API}/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200, res.text
    erased = res.json()["erased"]
    assert erased["user"] == 1
    assert erased["chat_messages"] >= 1
    assert erased["agent_runs_anonymized"] >= 1

    # The token is dead: the user no longer exists.
    assert (
        await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 401
    # And they cannot log back in.
    login = await client.post(
        f"{API}/auth/login", json={"email": email, "password": "password123"}
    )
    assert login.status_code == 401

    db = SessionLocal()
    try:
        assert db.get(User, uid) is None
        assert db.scalar(select(ChatHistory).where(ChatHistory.learner_id == uid)) is None
        # The agent run survives but is no longer attributable.
        run = db.get(AgentRun, run_id)
        assert run is not None and run.user_id is None
        # An erasure record remains, with no actor.
        assert db.scalar(
            select(AuditLog).where(
                AuditLog.action == "user.erased", AuditLog.target_id == str(uid)
            )
        ) is not None
    finally:
        db.close()


async def test_retention_purge(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_emails", ["retention-admin@example.com"])
    admin = await _signup_and_login(client, "retention-admin@example.com", "teacher")
    headers = {"Authorization": f"Bearer {admin}"}

    email = "retention-subject@example.com"
    await _signup_and_login(client, email)
    uid = _uid(email)
    old = datetime.now(timezone.utc) - timedelta(days=100)
    _seed_chat(uid, "old message", when=old)
    _seed_chat(uid, "recent message")
    _seed_agent_run(uid, when=old)

    res = await client.post(
        f"{API}/admin/maintenance/purge?chat_days=30&agent_run_days=30", headers=headers
    )
    assert res.status_code == 200, res.text
    purged = res.json()["purged"]
    assert purged["chat_messages"] >= 1
    assert purged["agent_runs"] >= 1

    db = SessionLocal()
    try:
        texts = db.scalars(
            select(ChatHistory.text).where(ChatHistory.learner_id == uid)
        ).all()
        assert "old message" not in texts
        assert "recent message" in texts
    finally:
        db.close()


async def test_purge_requires_admin(client, learner_token):
    res = await client.post(
        f"{API}/admin/maintenance/purge",
        headers={"Authorization": f"Bearer {learner_token}"},
    )
    assert res.status_code == 403
