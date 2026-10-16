"""Auth & authorization regression tests (the top audit findings)."""

from __future__ import annotations

import pytest

API = "/api/v1"
pytestmark = pytest.mark.anyio


async def test_signup_then_login_returns_tokens(client):
    res = await client.post(
        f"{API}/auth/signup",
        json={"name": "Ada", "email": "ada@example.com", "password": "supersecret1"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["email"] == "ada@example.com"
    assert "password" not in res.json()

    res = await client.post(f"{API}/auth/login", json={"email": "ada@example.com", "password": "supersecret1"})
    assert res.status_code == 200
    body = res.json()
    assert body["tokens"]["access_token"]
    assert body["user"]["email"] == "ada@example.com"


async def test_duplicate_email_rejected(client):
    payload = {"name": "Dup", "email": "dup@example.com", "password": "supersecret1"}
    assert (await client.post(f"{API}/auth/signup", json=payload)).status_code == 201
    assert (await client.post(f"{API}/auth/signup", json=payload)).status_code == 400


async def test_invalid_password_rejected(client):
    await client.post(
        f"{API}/auth/signup",
        json={"name": "Bob", "email": "bob@example.com", "password": "supersecret1"},
    )
    res = await client.post(f"{API}/auth/login", json={"email": "bob@example.com", "password": "wrong-password"})
    assert res.status_code == 401


async def test_protected_routes_require_authentication(client):
    assert (await client.get(f"{API}/auth/me")).status_code == 401
    assert (await client.get(f"{API}/progress/me")).status_code == 401
    assert (await client.get(f"{API}/chat/sessions")).status_code == 401


async def test_valid_token_grants_me(client, learner_token):
    res = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {learner_token}"})
    assert res.status_code == 200
    assert res.json()["email"] == "learner@test.io"


async def test_bad_token_rejected(client):
    res = await client.get(f"{API}/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert res.status_code == 401


async def test_chat_data_is_scoped_to_the_token_owner(client, learner_token, teacher_token):
    """Regression for the IDOR finding: user B must not see user A's data."""
    h_learner = {"Authorization": f"Bearer {learner_token}"}
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}

    # learner writes a session (agent call is disabled, but the user turn persists)
    await client.post(
        f"{API}/chat/messages",
        json={"text": "hangman", "session_id": "s_learner"},
        headers=h_learner,
    )

    teacher_sessions = (await client.get(f"{API}/chat/sessions", headers=h_teacher)).json()
    assert all(s["session_id"] != "s_learner" for s in teacher_sessions)

    # knowing a session id is not enough — identity is server-derived
    res = await client.get(f"{API}/chat/sessions/s_learner/messages", headers=h_teacher)
    assert res.status_code == 200
    assert res.json() == []


async def test_agent_unconfigured_returns_503_not_fake_success(client, learner_token):
    """Regression: a failed agent call must not be reported as success."""
    res = await client.post(
        f"{API}/chat/messages",
        json={"text": "quiz me please", "session_id": "s_offline"},
        headers={"Authorization": f"Bearer {learner_token}"},
    )
    assert res.status_code == 503
    assert res.json()["code"] == "agent_unconfigured"
