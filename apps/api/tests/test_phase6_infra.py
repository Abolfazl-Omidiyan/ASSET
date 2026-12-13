"""Phase 6 — infra tests: request-id correlation, readiness probe, rate limiting."""

from __future__ import annotations

import pytest

from app.core import cache
from app.core.config import settings

API = "/api/v1"
pytestmark = pytest.mark.anyio


async def test_request_id_header_generated_when_absent(client):
    res = await client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("x-request-id")


async def test_request_id_header_propagated_when_supplied(client):
    res = await client.get("/health", headers={"X-Request-ID": "abc-123-rid"})
    assert res.headers.get("x-request-id") == "abc-123-rid"


async def test_readiness_probe_reports_db_up(client):
    res = await client.get("/health/ready")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "up"}


async def test_readiness_failure_is_generic_and_logged(
    client, monkeypatch, caplog
):
    class BrokenConnection:
        def __enter__(self):
            raise RuntimeError("postgresql://user:supersecret@db.internal/asset")

        def __exit__(self, *args):
            return False

    class BrokenEngine:
        def connect(self):
            return BrokenConnection()

    monkeypatch.setattr("app.main.engine", BrokenEngine())
    with caplog.at_level("ERROR", logger="asset.health"):
        res = await client.get("/health/ready")
    assert res.status_code == 503
    assert res.json() == {"status": "unavailable", "database": "down"}
    assert "supersecret" not in res.text
    assert "supersecret" in caplog.text


async def test_health_exposes_no_secrets(client):
    body = (await client.get("/health")).json()
    assert body["status"] == "ok"
    assert "agent_configured" in body
    # No key material or provider URLs.
    assert not any("key" in k.lower() for k in body)


async def test_failed_logins_are_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit", 3)
    monkeypatch.setattr(settings, "login_rate_window_s", 300)
    cache.reset_local_store()

    await client.post(
        f"{API}/auth/signup",
        json={"name": "Limit", "email": "limit@example.com", "password": "supersecret1"},
    )
    payload = {"email": "limit@example.com", "password": "wrong-password"}

    # The first `limit` failures are normal 401s...
    for _ in range(3):
        assert (await client.post(f"{API}/auth/login", json=payload)).status_code == 401

    # ...the next attempt is throttled before even checking credentials.
    throttled = await client.post(f"{API}/auth/login", json=payload)
    assert throttled.status_code == 429


async def test_successful_logins_do_not_consume_rate_budget(client, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit", 2)
    cache.reset_local_store()

    await client.post(
        f"{API}/auth/signup",
        json={"name": "Fresh", "email": "fresh@example.com", "password": "supersecret1"},
    )
    good = {"email": "fresh@example.com", "password": "supersecret1"}
    for _ in range(4):
        assert (await client.post(f"{API}/auth/login", json=good)).status_code == 200
