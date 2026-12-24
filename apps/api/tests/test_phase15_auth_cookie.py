"""Phase 15: refresh-token httpOnly cookie hardening.

The refresh JWT must never appear in a JSON body — it is delivered as an
HttpOnly, SameSite=Lax cookie at login and rotated on every refresh. The legacy
inline-body variant stays available for non-browser (CLI/test) clients.
"""

from __future__ import annotations

import httpx
import pytest

API = "/api/v1"
pytestmark = pytest.mark.anyio


async def _signup(client: httpx.AsyncClient, email: str) -> None:
    res = await client.post(
        f"{API}/auth/signup",
        json={"name": "Cookie Test", "email": email, "password": "supersecret1"},
    )
    assert res.status_code in (201, 400)  # 400 = already exists (shared test DB)


async def test_login_returns_access_token_only_and_sets_cookie(client):
    email = "cookie_body@example.com"
    await _signup(client, email)
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": "supersecret1"})
    assert res.status_code == 200, res.text

    body = res.json()
    assert body["tokens"]["access_token"]
    assert "refresh_token" not in body["tokens"]

    cookie_header = res.headers.get("set-cookie", "")
    assert "asset_refresh=" in cookie_header
    # httpOnly stays out of JavaScript; SameSite=Lax blocks cross-site replay.
    assert "httponly" in cookie_header.lower()
    assert "samesite=lax" in cookie_header.lower()


async def test_refresh_with_cookie_rotates_and_issues_new_access(client):
    email = "cookie_rotate@example.com"
    await _signup(client, email)
    await client.post(f"{API}/auth/login", json={"email": email, "password": "supersecret1"})

    res = await client.post(f"{API}/auth/refresh")
    assert res.status_code == 200, res.text
    access = res.json()["access_token"]
    assert access

    me = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["email"] == email

    # The refresh cookie was rotated (a fresh one is set on the response).
    assert "asset_refresh=" in res.headers.get("set-cookie", "")


async def test_refresh_without_cookie_or_body_is_401():
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as fresh:
        res = await fresh.post(f"{API}/auth/refresh", json={})
        assert res.status_code == 401


async def test_refresh_accepts_inline_body_variant():
    """Legacy non-browser clients may POST the token inline (no cookie jar)."""
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as fresh:
        email = "cookie_inline@example.com"
        await _signup(fresh, email)
        res = await fresh.post(f"{API}/auth/login", json={"email": email, "password": "supersecret1"})
        assert res.status_code == 200
        # Deliberately drop the cookie jar: use only the body token.
        refresh_token = res.cookies.get("asset_refresh")
        assert refresh_token

        jarless = httpx.AsyncClient(transport=httpx.ASGITransport(app=_app()), base_url="http://test")
        try:
            res2 = await jarless.post(f"{API}/auth/refresh", json={"refresh_token": refresh_token})
            assert res2.status_code == 200, res2.text
            assert res2.json()["access_token"]
        finally:
            await jarless.aclose()


async def test_bad_body_refresh_rejected():
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as fresh:
        res = await fresh.post(f"{API}/auth/refresh", json={"refresh_token": "not-a-token"})
        assert res.status_code == 401


async def test_logout_clears_cookie(client):
    email = "cookie_logout@example.com"
    await _signup(client, email)
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": "supersecret1"})
    assert res.status_code == 200

    out = await client.post(f"{API}/auth/logout")
    assert out.status_code == 200

    # The cleared cookie jar can no longer mint access tokens.
    denied = await client.post(f"{API}/auth/refresh")
    assert denied.status_code == 401


async def test_cookie_flags_follow_secure_configuration(client, monkeypatch):
    """Secure config: issued AND cleared cookies carry Secure + mirrored
    HttpOnly/SameSite/Path; insecure config: neither does."""
    from app.core.config import settings

    email = "cookie_flags@example.com"
    await _signup(client, email)

    monkeypatch.setattr(settings, "cookie_secure", True)
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": "supersecret1"})
    assert res.status_code == 200
    issued = res.headers.get("set-cookie", "").lower()
    assert "; secure" in issued and "httponly" in issued and "samesite=lax" in issued
    assert "domain=" not in issued  # host-only scope

    out = await client.post(f"{API}/auth/logout")
    cleared = out.headers.get("set-cookie", "").lower()
    assert "asset_refresh=" in cleared
    assert "; secure" in cleared and "httponly" in cleared and "samesite=lax" in cleared
    assert "path=/" in cleared and "max-age=0" in cleared.replace(" ", "")
    assert "domain=" not in cleared

    monkeypatch.setattr(settings, "cookie_secure", False)
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": "supersecret1"})
    assert res.status_code == 200
    issued = res.headers.get("set-cookie", "").lower()
    assert "; secure" not in issued
    out = await client.post(f"{API}/auth/logout")
    cleared = out.headers.get("set-cookie", "").lower()
    assert "; secure" not in cleared and "httponly" in cleared


def _app():
    from app.main import app

    return app
