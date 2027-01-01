"""M3: deterministic security regression tests for generated-app previews.

Covers owner/session authorization, cross-user/cross-project substitution,
expiry/tampering, scope-separated asset capabilities, response headers/CSP,
MIME/nosniff, CORS (no wildcard), logout revocation, access-log redaction,
and public-preview compatibility. Browser-enforced sandbox behavior and
deployed-origin checks are documented in docs/M3_PREVIEW_ISOLATION.md.
"""

from __future__ import annotations

import io
import logging
import secrets
import zipfile
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models.studio_app import StudioAppVersion
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services.builder import service as builder_service
from app.services.builder.storage import get_artifact_store
from tests.test_studio_builder_github import _make_job, _make_project, finalize_test_job

pytestmark = pytest.mark.anyio

PROMPT = "Create a B1 travel vocabulary matching game."
API = "/api/v1"


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _signup_login(client: httpx.AsyncClient, role: str = "teacher") -> tuple[str, str]:
    email = f"m3-{secrets.token_hex(5)}@example.com"
    r = await client.post(
        f"{API}/auth/signup",
        json={"name": "M3 user", "email": email, "password": "password123", "role": role},
    )
    assert r.status_code == 201, r.text
    r = await client.post(
        f"{API}/auth/login", json={"email": email, "password": "password123"}
    )
    assert r.status_code == 200, r.text
    return r.json()["tokens"]["access_token"], email


def _build_mock_version(db, owner, project) -> int:
    job = _make_job(db, project, owner, PROMPT)
    outcome = builder_service.execute_app_job(db, job, project, owner, PROMPT)
    assert outcome.kind == "artifact", outcome.error_code
    finalize_test_job(db, job)
    return outcome.version_id


def _create_project_for_email(email: str, *, custom_artifact: bool = False) -> tuple[int, int, int]:
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == email))
        assert owner is not None
        project = StudioProject(
            owner_id=owner.id,
            chat_session_id=f"m3-{secrets.token_hex(5)}",
            title="M3 preview project",
            status="draft",
            kind="app",
        )
        db.add(project)
        db.commit()
        db.refresh(project)
        vid = _build_mock_version(db, owner, project)
        if custom_artifact:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr(
                    "dist/index.html",
                    '<!doctype html><html><head>'
                    '<link rel="stylesheet" href="/assets/app.css"></head>'
                    '<body><script type="module" src="/assets/app.js?v=1"></script>'
                    '<a href="/assets/data.bin">data</a></body></html>',
                )
                zf.writestr("dist/assets/app.js", "console.log('m3 preview');")
                zf.writestr("dist/assets/app.css", "body{color:#111}")
                zf.writestr("dist/assets/data.bin", b"\x00\x01binary")
            key = get_artifact_store().put(buf.getvalue())
            version = db.get(StudioAppVersion, vid)
            assert version is not None
            version.artifact_key = key
            db.commit()
        return owner.id, project.id, vid


def _asset_urls(html: str, prefix: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for name in ("app.js", "app.css", "data.bin"):
        marker = f"{prefix}/assets/{name}?"
        start = html.index(marker)
        end = html.index('"', start)
        result[name] = html[start:end]
    return result


async def test_preview_entry_requires_owner_session_and_fails_closed():
    async with (
        _client() as owner_client,
        _client() as other_client,
        _client() as anon_client,
        _client() as bearer_client,
    ):
        owner_token, owner_email = await _signup_login(owner_client)
        other_token, _other_email = await _signup_login(other_client)
        owner_id, project_id, vid = _create_project_for_email(owner_email)

        # Cross-owner minting fails with the same 404 as unknown projects.
        r = await other_client.post(
            f"{API}/studio/projects/{project_id}/app/versions/{vid}/preview-url",
            headers={"Authorization": f"Bearer {other_token}"},
        )
        assert r.status_code == 404, r.text

        r = await owner_client.post(
            f"{API}/studio/projects/{project_id}/app/versions/{vid}/preview-url",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        assert r.status_code == 200, r.text
        url = r.json()["url"]
        assert url.startswith(f"{API}/studio/projects/{project_id}/app/versions/{vid}/preview")
        entry_token = parse_qs(urlparse(url).query)["t"][0]

        # Owner's session cookie authorizes the entry document.
        r = await owner_client.get(url)
        assert r.status_code == 200, r.text
        assert "mock-build" in r.text

        # Owner's Bearer access token also works for API clients.
        r = await bearer_client.get(
            url, headers={"Authorization": f"Bearer {owner_token}"}
        )
        assert r.status_code == 200, r.text

        # No credentials / another signed-in user / conflicting identities fail.
        r = await anon_client.get(url)
        assert r.status_code == 403
        r = await other_client.get(url)
        assert r.status_code == 403
        r = await other_client.get(
            url, headers={"Authorization": f"Bearer {other_token}"}
        )
        assert r.status_code == 403
        r = await anon_client.get(
            url, headers={"Authorization": f"Bearer {other_token}"}
        )
        assert r.status_code == 403
        r = await owner_client.get(
            url, headers={"Authorization": f"Bearer {other_token}"}
        )
        assert r.status_code == 403

        # Path ID substitution invalidates the owner-bound HMAC.
        substituted = url.replace(f"/versions/{vid}/preview", f"/versions/{vid + 999}/preview")
        r = await owner_client.get(substituted)
        assert r.status_code == 403

        # Tampered and expired capabilities fail closed over HTTP too.
        tampered = url.replace(f"t={entry_token}", "t=" + "0" * 64)
        r = await owner_client.get(tampered)
        assert r.status_code == 403
        expired_token = builder_service._preview_token(
            project_id, vid, owner_id, 0, "entry"
        )
        r = await owner_client.get(
            f"{API}/studio/projects/{project_id}/app/versions/{vid}/preview"
            f"?exp=0&t={expired_token}"
        )
        assert r.status_code == 403

        # A malformed/foreign refresh cookie cannot sneak past the session check.
        r = await anon_client.get(
            url, headers={"Cookie": "asset_refresh=not-a-jwt; asset_auth=1"}
        )
        assert r.status_code == 403

        # Logout clears the session cookie, revoking preview access immediately.
        r = await owner_client.post(f"{API}/auth/logout")
        assert r.status_code == 200
        r = await owner_client.get(url)
        assert r.status_code == 403


def test_preview_tokens_are_owner_and_scope_bound():
    with SessionLocal() as db:
        owner_a, project_a = _make_project(db)
        vid_a = _build_mock_version(db, owner_a, project_a)
        owner_b, project_b = _make_project(db)
        vid_b = _build_mock_version(db, owner_b, project_b)
        minted = builder_service.mint_app_preview_url(db, project_a, vid_a)
        q = parse_qs(urlparse(minted["url"]).query)
        exp, entry_token = int(q["exp"][0]), q["t"][0]

        # Entry token + owner identity works for index.
        html, media = builder_service.read_app_preview_file(
            db, project_a.id, vid_a, "", exp, entry_token, owner_id=owner_a.id
        )
        assert media.startswith("text/html")
        assert b"mock-build" in html

        # Entry token without the owner identity cannot read the index.
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(
                db, project_a.id, vid_a, "", exp, entry_token, owner_id=None
            )
        assert ei.value.status_code == 403

        # Another signed-in user cannot use the owner's entry token.
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(
                db, project_a.id, vid_a, "", exp, entry_token, owner_id=owner_b.id
            )
        assert ei.value.status_code == 403

        # Entry token cannot fetch assets without the owner session (asset
        # scope is distinct and only emitted by the authorized HTML response).
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(
                db,
                project_a.id,
                vid_a,
                "assets/index.js",
                exp,
                entry_token,
                owner_id=None,
            )
        assert ei.value.status_code == 403

        # Asset capability works cookie-less for opaque-origin rendering, but
        # a different signed-in user is still rejected.
        asset_token = builder_service._preview_token(
            project_a.id, vid_a, owner_a.id, exp, "asset"
        )
        asset_data, _ = builder_service.read_app_preview_file(
            db,
            project_a.id,
            vid_a,
            "assets/index.js",
            exp,
            asset_token,
            owner_id=None,
        )
        assert b"mock bundle" in asset_data
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(
                db,
                project_a.id,
                vid_a,
                "assets/index.js",
                exp,
                asset_token,
                owner_id=owner_b.id,
            )
        assert ei.value.status_code == 403

        # Cross-project / cross-version token substitution fails.
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(
                db, project_b.id, vid_a, "", exp, entry_token, owner_id=owner_a.id
            )
        assert ei.value.status_code == 403
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(
                db, project_b.id, vid_b, "", exp, entry_token, owner_id=owner_b.id
            )
        assert ei.value.status_code == 403

        # Tampered token and expired token fail closed.
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(
                db, project_a.id, vid_a, "", exp, "0" * 64, owner_id=owner_a.id
            )
        assert ei.value.status_code == 403
        expired = builder_service._preview_token(
            project_a.id, vid_a, owner_a.id, 0, "entry"
        )
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(
                db, project_a.id, vid_a, "", 0, expired, owner_id=owner_a.id
            )
        assert ei.value.status_code == 403


async def test_preview_headers_csp_mime_and_cors_restricted():
    async with (
        _client() as owner_client,
        _client() as anon_client,
        _client() as other_client,
    ):
        owner_token, owner_email = await _signup_login(owner_client)
        await _signup_login(other_client)
        _owner_id, project_id, vid = _create_project_for_email(
            owner_email, custom_artifact=True
        )
        r = await owner_client.post(
            f"{API}/studio/projects/{project_id}/app/versions/{vid}/preview-url",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        assert r.status_code == 200, r.text
        url = r.json()["url"]

        r = await owner_client.get(url)
        assert r.status_code == 200, r.text
        headers = r.headers
        csp = headers.get("content-security-policy", "")
        for directive in (
            "sandbox allow-scripts",
            "default-src 'none'",
            "script-src 'self'",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "font-src 'self' data:",
            "connect-src 'none'",
            "object-src 'none'",
            "base-uri 'none'",
            "form-action 'none'",
            "frame-ancestors 'self'",
        ):
            assert directive in csp, directive
        assert "allow-same-origin" not in csp
        assert "unsafe-eval" not in csp
        assert "connect-src *" not in csp
        assert headers.get("x-content-type-options") == "nosniff"
        assert headers.get("referrer-policy") == "no-referrer"
        assert headers.get("cache-control") == "private, no-store"
        permissions = headers.get("permissions-policy", "")
        for feature in ("camera=()", "microphone=()", "geolocation=()", "payment=()"):
            assert feature in permissions
        assert headers.get("content-type", "").startswith("text/html")
        assert "location" not in headers
        assert "access-control-allow-origin" not in headers

        prefix = f"{API}/studio/projects/{project_id}/app/versions/{vid}/preview"
        assets = _asset_urls(r.text, prefix)
        exp = parse_qs(urlparse(url).query)["exp"][0]
        # Existing cache-busting query parameters are preserved and the
        # authorization query is appended with `&` (legitimate preview).
        assert "app.js?v=1&exp=" in r.text
        assert "&t=" in assets["app.js"]

        # Opaque-origin asset fetches are allowed only with the asset-scoped
        # token, receive a matching literal `null` ACAO (never `*`), and keep
        # nosniff + MIME types.
        r = await anon_client.get(
            assets["app.js"], headers={"Origin": "null"}
        )
        assert r.status_code == 200, r.text
        assert r.headers.get("content-type", "").startswith("text/javascript")
        assert r.headers.get("x-content-type-options") == "nosniff"
        assert r.headers.get("access-control-allow-origin") == "null"
        assert "Origin" in r.headers.get("vary", "")

        # Another signed-in user cannot use a copied asset capability.
        r = await other_client.get(
            assets["app.js"], headers={"Origin": "null"}
        )
        assert r.status_code == 403

        # Tampered asset capability fails closed even without a session.
        asset_token = parse_qs(urlparse(assets["app.js"]).query)["t"][0]
        tampered_asset = assets["app.js"].replace(asset_token, "0" * 64)
        r = await anon_client.get(tampered_asset, headers={"Origin": "null"})
        assert r.status_code == 403

        r = await anon_client.get(assets["app.css"])
        assert r.status_code == 200, r.text
        assert r.headers.get("content-type", "").startswith("text/css")
        assert r.headers.get("x-content-type-options") == "nosniff"
        assert "access-control-allow-origin" not in r.headers

        r = await anon_client.get(assets["data.bin"])
        assert r.status_code == 200, r.text
        assert r.headers.get("content-type", "").startswith("application/octet-stream")
        assert r.headers.get("x-content-type-options") == "nosniff"

        # Non-opaque origins never receive a readable CORS grant.
        r = await anon_client.get(
            assets["app.js"], headers={"Origin": "https://evil.example"}
        )
        assert r.status_code == 200
        assert r.headers.get("access-control-allow-origin") is None

        # The entry token alone cannot fetch assets from any origin.
        entry_token = parse_qs(urlparse(url).query)["t"][0]
        tampered = assets["app.js"].replace(
            parse_qs(urlparse(assets["app.js"]).query)["t"][0], entry_token
        )
        r = await anon_client.get(tampered)
        assert r.status_code == 403
        assert exp  # expiry was parsed and is part of the URL query


async def test_public_preview_remains_playable_with_hardened_headers():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build_mock_version(db, owner, project)
        summary = builder_service.publish_app_version(db, project, vid)
        share = summary["share_token"]

    async with _client() as anon_client:
        r = await anon_client.get(
            f"{API}/studio/public/apps/{share}", headers={"Origin": "null"}
        )
        assert r.status_code == 200, r.text
        assert "mock-build" in r.text
        headers = r.headers
        csp = headers.get("content-security-policy", "")
        assert "sandbox allow-scripts" in csp
        assert "connect-src 'none'" in csp
        assert "frame-ancestors 'self'" in csp
        assert headers.get("x-content-type-options") == "nosniff"
        assert headers.get("referrer-policy") == "no-referrer"
        assert headers.get("access-control-allow-origin") == "null"
        assert headers.get("access-control-allow-origin") != "*"

        r = await anon_client.get(f"{API}/studio/public/apps/{share}/assets/index.js")
        assert r.status_code == 200, r.text
        assert r.headers.get("x-content-type-options") == "nosniff"

        # Unknown share token stays fail-closed.
        r = await anon_client.get(f"{API}/studio/public/apps/not-a-real-token")
        assert r.status_code == 404


async def test_preview_access_log_does_not_leak_query_tokens(caplog):
    caplog.set_level(logging.INFO, logger="asset.access")
    assert logging.getLogger("uvicorn.access").disabled is True
    async with _client() as owner_client:
        owner_token, owner_email = await _signup_login(owner_client)
        _owner_id, project_id, vid = _create_project_for_email(owner_email)
        r = await owner_client.post(
            f"{API}/studio/projects/{project_id}/app/versions/{vid}/preview-url",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        assert r.status_code == 200
        url = r.json()["url"]
        token = parse_qs(urlparse(url).query)["t"][0]
        r = await owner_client.get(url)
        assert r.status_code == 200
        access_lines = [
            rec.getMessage() for rec in caplog.records if rec.name == "asset.access"
        ]
        access_log = "\n".join(access_lines)
        assert token not in access_log
        assert "?exp=" not in access_log
        assert "t=" not in access_log
        assert (
            f"/api/v1/studio/projects/{project_id}/app/versions/{vid}/preview"
            in access_log
        )
        # No configured logger at INFO should emit the tokenized URL.
        assert token not in caplog.text
