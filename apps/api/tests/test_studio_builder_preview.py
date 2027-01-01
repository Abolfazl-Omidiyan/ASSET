"""Phase VPS-3: real preview delivery for built Studio apps.

Signed, owner-scoped preview URLs serve dist files from the stored artifact
(mock tarball and GitHub-executor zip shapes), with absolute asset URLs
rewritten under the signed prefix. Token tampering, expiry, cross-owner
minting, and path traversal must all fail closed.
"""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi import HTTPException

from app.db.session import SessionLocal
from app.models.studio_app import StudioAppVersion
from app.services.builder import service as builder_service
from app.services.builder.storage import get_artifact_store
from tests.test_studio_builder_github import _make_job, _make_project, finalize_test_job

pytestmark = pytest.mark.anyio


def _parse_preview_url(url: str):
    _base, _, query = url.partition("?")
    params = dict(part.split("=", 1) for part in query.split("&") if "=" in part)
    return int(params["exp"]), params["t"]


def _build_mock_version(db, owner, project):
    job = _make_job(db, project, owner, "Create a B1 travel vocabulary matching game.")
    outcome = builder_service.execute_app_job(
        db, job, project, owner, "Create a B1 travel vocabulary matching game."
    )
    assert outcome.kind == "artifact", outcome.error_code
    finalize_test_job(db, job)
    return outcome.version_id


def test_preview_serves_mock_artifact_files():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build_mock_version(db, owner, project)
        minted = builder_service.mint_app_preview_url(db, project, vid)
        exp, token = _parse_preview_url(minted["url"])

        data, media = builder_service.read_app_preview_file(db, project.id, vid, "", exp, token)
        assert media.startswith("text/html")
        assert b"mock-build" in data

        data, media = builder_service.read_app_preview_file(
            db, project.id, vid, "assets/index.js", exp, token
        )
        assert b"mock bundle" in data


def test_preview_rewrites_zip_asset_urls_under_signed_prefix():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build_mock_version(db, owner, project)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "dist/index.html",
                '<html><head><link href="/assets/index-AbC123.css" rel="stylesheet"></head>'
                '<body><script src="/assets/index-XyZ789.js"></script></body></html>',
            )
            zf.writestr("dist/assets/index-XyZ789.js", b"console.log('game')")
            zf.writestr("dist/assets/index-AbC123.css", b"body{}")
        raw = buf.getvalue()
        key = get_artifact_store().put(raw)
        version = db.get(StudioAppVersion, vid)
        version.artifact_key = key
        db.commit()

        minted = builder_service.mint_app_preview_url(db, project, vid)
        exp, token = _parse_preview_url(minted["url"])
        data, _ = builder_service.read_app_preview_file(
            db, project.id, vid, "", exp, token, owner_id=owner.id
        )
        html = data.decode()
        prefix = f"/api/v1/studio/projects/{project.id}/app/versions/{vid}/preview"
        # Asset URLs carry a separate asset-scoped token (never the entry token).
        assert f"{prefix}/assets/index-XyZ789.js?exp={exp}&t=" in html
        assert f"{prefix}/assets/index-AbC123.css?exp={exp}&t=" in html
        js_token = html.split("index-XyZ789.js?exp=", 1)[1].split('"', 1)[0]
        js_exp, js_t = js_token.split("&t=", 1)
        assert int(js_exp) == exp
        assert js_t != token

        js, _ = builder_service.read_app_preview_file(
            db, project.id, vid, "assets/index-XyZ789.js", int(js_exp), js_t
        )
        assert js == b"console.log('game')"


def test_preview_rejects_tampered_expired_and_wrong_version_tokens():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build_mock_version(db, owner, project)
        exp, token = _parse_preview_url(builder_service.mint_app_preview_url(db, project, vid)["url"])

        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(db, project.id, vid, "", exp, "0" * 64)
        assert ei.value.status_code == 403

        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(db, project.id, vid, "", 0, token)
        assert ei.value.status_code == 403

        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(db, project.id, vid + 999, "", exp, token)
        assert ei.value.status_code == 403


def _game_zip(entries_extra=None, result=None):
    import json as _json

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("dist/index.html", "<html><body>game</body></html>")
        zf.writestr("dist/assets/index.js", "// game bundle")
        zf.writestr("result.json", _json.dumps(result or {
            "ok": True,
            "smoke_checks": {
                "index_html": True, "js_asset": True,
                "runtime_load": True, "runtime_root_nonempty": True,
                "runtime_no_page_errors": True,
            },
            "adversarial_checks": {
                "sudo_denied": True, "runtime_token_unavailable": True,
                "metadata_blocked": True, "egress_blocked": True,
            },
        }))
        for name, data in (entries_extra or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_real_game_zip_passes_executor_artifact_validation():
    # VPS-5A: the artifact shape the GitHub workflow uploads (dist/ +
    # result.json with all-true adversarial checks) must pass the executor's
    # own validation — the same code path used live in 9C-5E.
    from app.services.builder.github_executor import GitHubActionsExecutor

    executor = GitHubActionsExecutor(http_client=object(), poll_interval_s=0.01, timeout_s=30)
    outcome = executor._validate_and_build_outcome(_game_zip(), 0)
    assert outcome.ok, outcome.errors
    assert outcome.artifact_bytes


def test_artifact_contract_rejects_invalid_fixtures():
    from app.services.builder.github_executor import GitHubActionsExecutor
    from app.services.builder.types import BuilderError

    executor = GitHubActionsExecutor(http_client=object(), poll_interval_s=0.01, timeout_s=30)

    # Path traversal entry
    outcome = executor._validate_and_build_outcome(
        _game_zip({"../evil.txt": b"x"}), 0
    )
    assert not outcome.ok and outcome.error_code == "build_failed"

    # Oversized single file (>25MB uncompressed per-file cap; zeros compress)
    outcome = executor._validate_and_build_outcome(
        _game_zip({"dist/assets/big.bin": b"\x00" * (26 * 1024 * 1024)}), 0
    )
    assert not outcome.ok and outcome.error_code == "build_failed"

    # Forged success without adversarial evidence
    outcome = executor._validate_and_build_outcome(
        _game_zip(result={"ok": True, "smoke_checks": {"index_html": True, "js_asset": True}}), 0
    )
    assert not outcome.ok and outcome.error_code == "build_failed"

    # Malformed (not a zip at all) fails closed with BuilderError
    with pytest.raises(BuilderError):
        executor._validate_and_build_outcome(b"this is not a zip", 0)


def test_preview_csp_frame_ancestors_from_setting(monkeypatch):
    from app.api.v1.routers.studio import _preview_csp
    from app.core.config import settings

    monkeypatch.setattr(settings, "studio_preview_parent_origin", "", raising=False)
    assert _preview_csp().endswith("frame-ancestors 'self'")

    monkeypatch.setattr(
        settings, "studio_preview_parent_origin", "http://localhost:3000/", raising=False
    )
    assert _preview_csp().endswith("frame-ancestors http://localhost:3000")

    monkeypatch.setattr(
        settings, "studio_preview_parent_origin", "https://evil.example/path", raising=False
    )
    assert _preview_csp().endswith("frame-ancestors 'self'")


def test_preview_cross_owner_mint_and_traversal_rejected():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build_mock_version(db, owner, project)
        _other_owner, other_project = _make_project(db)

        with pytest.raises(HTTPException) as ei:
            builder_service.mint_app_preview_url(db, other_project, vid)
        assert ei.value.status_code == 404

        exp, token = _parse_preview_url(builder_service.mint_app_preview_url(db, project, vid)["url"])
        with pytest.raises(HTTPException) as ei:
            builder_service.read_app_preview_file(db, project.id, vid, "../secret", exp, token)
        assert ei.value.status_code == 404
