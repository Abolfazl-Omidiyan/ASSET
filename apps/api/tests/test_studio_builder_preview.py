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
from tests.test_studio_builder_github import _make_job, _make_project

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
        data, _ = builder_service.read_app_preview_file(db, project.id, vid, "", exp, token)
        html = data.decode()
        prefix = f"/api/v1/studio/projects/{project.id}/app/versions/{vid}/preview"
        assert f'{prefix}/assets/index-XyZ789.js?exp={exp}&t={token}' in html
        assert f'{prefix}/assets/index-AbC123.css?exp={exp}&t={token}' in html

        js, _ = builder_service.read_app_preview_file(
            db, project.id, vid, "assets/index-XyZ789.js", exp, token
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
