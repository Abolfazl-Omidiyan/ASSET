"""Phase 15 — admin per-user usage rollup + agent-run drilldown.

Covers: `/admin/usage/users` (per-user tokens + activity summary),
`/admin/users/{id}/runs` (what one learner did with the agent, audited).
"""

from __future__ import annotations

import httpx
import pytest

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.chat import ChatHistory
from app.models.progress import Attempt
from app.services import observability

API = "/api/v1"
ADMIN_EMAIL = "usage-admin@example.com"
pytestmark = pytest.mark.anyio


@pytest.fixture
async def admin_token(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_emails", [ADMIN_EMAIL])
    await client.post(
        f"{API}/auth/signup",
        json={"name": "Admin", "email": ADMIN_EMAIL, "password": "password123", "role": "teacher"},
    )
    res = await client.post(
        f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": "password123"}
    )
    return res.json()["tokens"]["access_token"]


async def _make_learner(client: httpx.AsyncClient, email: str) -> int:
    await client.post(
        f"{API}/auth/signup",
        json={"name": email.split("@")[0], "email": email, "password": "password123"},
    )
    res = await client.post(
        f"{API}/auth/login", json={"email": email, "password": "password123"}
    )
    token = res.json()["tokens"]["access_token"]
    me = (await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})).json()
    return int(me["id"])


async def test_non_admin_forbidden(client, learner_token):
    for path in (f"{API}/admin/usage/users", f"{API}/admin/users/1/runs"):
        res = await client.get(path, headers={"Authorization": f"Bearer {learner_token}"})
        assert res.status_code == 403


async def test_unauthenticated_forbidden_on_usage_users(client):
    assert (await client.get(f"{API}/admin/usage/users")).status_code == 401


async def test_per_user_rollup_counts_tokens_and_activity(client, admin_token):
    email = "usage-rider@test.io"
    user_id = await _make_learner(client, email)

    db = SessionLocal()
    try:
        for _ in range(2):
            observability.record_run(
                db,
                user_id=user_id,
                flow="chat",
                step="tutor",
                agent="tutor",
                prompt_tokens=100,
                completion_tokens=50,
            )
        db.add(ChatHistory(learner_id=user_id, sender="user", text="hello"))
        db.add(ChatHistory(learner_id=user_id, sender="agent", text="Hi!"))
        db.add(Attempt(learner_id=user_id, is_correct=True))
        db.commit()
    finally:
        db.close()

    other_token = None
    _ = await _make_learner(client, "usage-idle@test.io")  # zero-activity user

    res = await client.get(
        f"{API}/admin/usage/users?days=14", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 200, res.text
    rows = {r["user_id"]: r for r in res.json()}

    rider = rows[user_id]
    assert rider["email"] == email
    assert rider["runs"] == 2
    assert rider["prompt_tokens"] == 200
    assert rider["completion_tokens"] == 100
    assert rider["tokens_total"] == 300
    assert rider["chat_messages"] == 2
    assert rider["attempts"] == 1
    assert rider["last_activity"] is not None
    # No raw auth material ever leaks through the rollup.
    assert "password" not in rider and "token" not in rider

    idle = next((r for r in rows.values() if r["email"] == "usage-idle@test.io"), None)
    assert idle is not None
    assert idle["tokens_total"] == 0 and idle["runs"] == 0 and idle["attempts"] == 0

    # Zero-activity users are still listed; totals sort descending first.
    totals = [r["tokens_total"] for r in res.json()]
    assert totals == sorted(totals, reverse=True)


async def test_404_unknown_user_runs(client, admin_token):
    res = await client.get(
        f"{API}/admin/users/999999/runs", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 404


async def test_user_runs_drilldown_is_audited(client, admin_token):
    user_id = await _make_learner(client, "usage-drill@test.io")
    db = SessionLocal()
    try:
        observability.record_run(db, user_id=user_id, flow="chat", step="tutor", agent="tutor")
        latest = observability.record_run(
            db,
            user_id=user_id,
            flow="chat",
            step="tutor",
            agent="tutor",
            prompt_tokens=10,
            completion_tokens=5,
        )
    finally:
        db.close()

    res = await client.get(
        f"{API}/admin/users/{user_id}/runs", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 200, res.text
    runs = res.json()
    assert len(runs) == 2
    assert runs[0]["id"] == latest.id  # newest first
    assert {"id", "step", "agent", "status", "prompt_tokens", "created_at"} <= set(runs[0])

    logs = (await client.get(
        f"{API}/admin/audit-logs?limit=20", headers={"Authorization": f"Bearer {admin_token}"}
    )).json()
    assert any(
        e["action"] == "admin.user.runs_viewed" and e["target_id"] == str(user_id) for e in logs
    ), logs


async def test_user_runs_newest_first_when_timestamps_tie(client, admin_token):
    # Regression: two runs sharing an identical created_at must still
    # return newest-first (higher id first) via the id tie-breaker.
    from datetime import UTC, datetime

    user_id = await _make_learner(client, "usage-tie@test.io")
    db = SessionLocal()
    try:
        first = observability.record_run(db, user_id=user_id, flow="chat", step="tutor", agent="tutor")
        second = observability.record_run(db, user_id=user_id, flow="chat", step="tutor", agent="tutor")
        same_instant = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        for run in (first, second):
            run.created_at = same_instant
        db.commit()
        assert second.id > first.id
    finally:
        db.close()

    res = await client.get(
        f"{API}/admin/users/{user_id}/runs", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res.status_code == 200, res.text
    runs = res.json()
    assert [r["id"] for r in runs] == [second.id, first.id]
