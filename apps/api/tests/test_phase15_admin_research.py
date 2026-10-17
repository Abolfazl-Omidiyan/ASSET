"""Phase 15 — admin research access: transcripts + full dataset export.

Covers: `/admin/users/{id}/conversations` (everything a person said to the
agent, audited) and `/admin/research/export` (complete dataset, optionally
anonymized, credentials never included).
"""

from __future__ import annotations

import httpx
import pytest

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.chat import ChatHistory

API = "/api/v1"
ADMIN_EMAIL = "research-admin@example.com"
pytestmark = pytest.mark.anyio


@pytest.fixture
async def admin_token(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_emails", [ADMIN_EMAIL])
    await client.post(
        f"{API}/auth/signup",
        json={"name": "Research Admin", "email": ADMIN_EMAIL, "password": "password123", "role": "teacher"},
    )
    res = await client.post(
        f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": "password123"}
    )
    return res.json()["tokens"]["access_token"]


async def _signup(client: httpx.AsyncClient, email: str, role: str = "learner") -> int:
    await client.post(
        f"{API}/auth/signup",
        json={"name": email.split("@")[0], "email": email, "password": "password123", "role": role},
    )
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": "password123"})
    me = (await client.get(
        f"{API}/auth/me", headers={"Authorization": f"Bearer {res.json()['tokens']['access_token']}"}
    )).json()
    return int(me["id"])


async def test_transcripts_and_export_forbidden_for_non_admin(client, learner_token):
    for path in (f"{API}/admin/users/1/conversations", f"{API}/admin/research/export"):
        res = await client.get(path, headers={"Authorization": f"Bearer {learner_token}"})
        assert res.status_code == 403


async def test_transcript_is_the_full_conversation_and_audited(client, admin_token):
    user_id = await _signup(client, "transcript-case@test.io")
    db = SessionLocal()
    try:
        db.add(ChatHistory(learner_id=user_id, sender="user", text="Hi, teach me past tense"))
        db.add(ChatHistory(learner_id=user_id, sender="agent", kind="text", text="Let's look at yesterday…"))
        db.add(ChatHistory(learner_id=user_id, sender="agent", kind="quiz", quiz_group="past_tense_q1", text="Choose the right verb"))
        db.commit()
    finally:
        db.close()

    res = await client.get(
        f"{API}/admin/users/{user_id}/conversations", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 200, res.text
    messages = res.json()
    assert len(messages) == 3
    assert [m["sender"] for m in messages] == ["user", "agent", "agent"]  # oldest first
    assert {m["kind"] for m in messages} == {None, "text", "quiz"}
    assert "password" not in messages[0]["text"].lower()

    logs = (await client.get(
        f"{API}/admin/audit-logs?limit=10", headers={"Authorization": f"Bearer {admin_token}"}
    )).json()
    assert any(e["action"] == "admin.user.conversations_viewed" for e in logs)


async def test_transcript_404_unknown_user(client, admin_token):
    res = await client.get(
        f"{API}/admin/users/987654/conversations", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 404


async def test_identified_export_covers_everyone_and_excludes_credentials(client, admin_token):
    await _signup(client, "export-learner-1@test.io")
    await _signup(client, "export-learner-2@test.io", role="teacher")

    res = await client.get(
        f"{API}/admin/research/export", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert set(data) == {
        "meta", "participants", "conversations", "attempts", "agent_runs",
        "feedback_events", "skill_mastery", "modules",
    }
    assert data["meta"]["counts"]["participants"] >= 3
    assert data["meta"]["anonymized"] is False

    blob = str(data)
    assert "password123" not in blob
    assert "password_hash" not in blob
    assert "export-learner-1@test.io" in blob  # identified mode keeps emails
    row = next(
        p for p in data["participants"] if p["name"] == "export-learner-1"
    )
    assert row["participant_id"].startswith("U")


async def test_anonymized_export_pseudonymizes_consistently(client, admin_token):
    res = await client.get(
        f"{API}/admin/research/export?anonymize=true", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["meta"]["anonymized"] is True

    # Anonymized mode strips identifying keys entirely.
    for p in data["participants"]:
        assert "email" not in p and "name" not in p and "interests" not in p
        assert p["participant_id"].startswith("P")
    ids = [p["participant_id"] for p in data["participants"]]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)  # unique
    # Rows reference participants through the same pseudonyms — consistency:
    conversations = data["conversations"]
    if conversations:
        assert all(c["participant"] in set(ids) for c in conversations)

    logs = (await client.get(
        f"{API}/admin/audit-logs?limit=5", headers={"Authorization": f"Bearer {admin_token}"}
    )).json()
    assert any(e["action"] == "admin.research.exported" for e in logs)
