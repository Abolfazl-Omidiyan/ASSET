"""Phase 7B — admin tooling: access control, role management, audit log."""

from __future__ import annotations

import httpx
import pytest

from app.core.config import settings

API = "/api/v1"
ADMIN_EMAIL = "boss@example.com"
pytestmark = pytest.mark.anyio


async def _signup_and_login(client: httpx.AsyncClient, email: str, role: str = "learner") -> str:
    await client.post(
        f"{API}/auth/signup",
        json={"name": f"{role} user", "email": email, "password": "password123", "role": role},
    )
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": "password123"})
    return res.json()["tokens"]["access_token"]


@pytest.fixture
async def admin_token(client, monkeypatch):
    """An admin created via the ADMIN_EMAILS bootstrap allow-list."""
    monkeypatch.setattr(settings, "admin_emails", [ADMIN_EMAIL])
    return await _signup_and_login(client, ADMIN_EMAIL, "teacher")


async def test_self_signup_cannot_choose_admin(client):
    res = await client.post(
        f"{API}/auth/signup",
        json={"name": "Sneaky", "email": "sneaky@example.com", "password": "password123", "role": "admin"},
    )
    assert res.status_code == 422


async def test_non_admin_is_forbidden(client, learner_token):
    res = await client.get(
        f"{API}/admin/stats", headers={"Authorization": f"Bearer {learner_token}"}
    )
    assert res.status_code == 403


async def test_admin_requires_authentication(client):
    assert (await client.get(f"{API}/admin/stats")).status_code == 401


async def test_bootstrap_email_becomes_admin(client, admin_token):
    res = await client.get(
        f"{API}/admin/stats", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total_users"] >= 1
    assert "admin" in body["users_by_role"]


async def test_admin_can_list_users_and_change_role(client, admin_token):
    headers = {"Authorization": f"Bearer {admin_token}"}
    learner = await _signup_and_login(client, "promote-me@example.com", "learner")

    listing = await client.get(f"{API}/admin/users", headers=headers)
    assert listing.status_code == 200
    target = next(u for u in listing.json()["items"] if u["email"] == "promote-me@example.com")
    assert target["role"] == "learner"

    updated = await client.patch(
        f"{API}/admin/users/{target['id']}", json={"role": "teacher"}, headers=headers
    )
    assert updated.status_code == 200
    assert updated.json()["role"] == "teacher"

    # The action is recorded in the audit trail.
    logs = (await client.get(f"{API}/admin/audit-logs", headers=headers)).json()
    assert any(
        log["action"] == "admin.user.updated" and log["target_id"] == str(target["id"])
        for log in logs
    )

    # The promoted user still works (token is valid).
    assert (await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {learner}"})).status_code == 200


async def test_admin_cannot_demote_self(client, admin_token):
    headers = {"Authorization": f"Bearer {admin_token}"}
    me = (await client.get(f"{API}/auth/me", headers=headers)).json()
    res = await client.patch(
        f"{API}/admin/users/{me['id']}", json={"role": "learner"}, headers=headers
    )
    assert res.status_code == 400


async def test_admin_usage_rollup(client, admin_token):
    res = await client.get(
        f"{API}/admin/usage", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 200
    assert isinstance(res.json(), list)


async def test_admin_can_moderate_module_status(client, admin_token, teacher_token):
    # Teacher generates nothing here (agent off), so create a valid pending
    # module with an initial version for the admin to publish.
    from app.db.session import SessionLocal
    from app.models.user import User
    from app.schemas.agent import AgentPayload
    from app.services import content_service

    db = SessionLocal()
    try:
        teacher = db.query(User).filter(User.email == "teacher@test.io").one()
        artifact = {
            "type": "quiz",
            "title": "Admin moderation target",
            "questions": [
                {
                    "id": "1",
                    "question": "q",
                    "options": ["a", "b"],
                    "answer": "a",
                }
            ],
        }
        module = content_service.create_module(
            db,
            teacher_id=teacher.id,
            prompt="admin moderation",
            module_type="quiz",
            level="Beginner",
            payload=AgentPayload(
                title="Admin moderation target",
                text_response="body",
                questions=[],
                artifact=artifact,
            ),
            confidence=0.8,
            status="pending",
            artifact=artifact,
        )
        module_id = module.id
    finally:
        db.close()

    headers = {"Authorization": f"Bearer {admin_token}"}
    res = await client.patch(
        f"{API}/admin/modules/{module_id}/status", json={"status": "published"}, headers=headers
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "published"
