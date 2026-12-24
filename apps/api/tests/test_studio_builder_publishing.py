"""Phase T2-A: secure publishing of built Studio applications.

Owner publishes an immutable built version; learners read it via a public
share-token URL with no teacher session; unpublishing revokes instantly;
newer builds never silently replace the published version.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.studio_app import StudioAppVersion
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services.builder import service as builder_service
from tests.test_studio_builder_github import _make_job, _make_project, finalize_test_job

pytestmark = pytest.mark.anyio

PROMPT = "Create a B1 travel vocabulary matching game."


def _build(db, project, owner, text=PROMPT):
    job = _make_job(db, project, owner, text)
    outcome = builder_service.execute_app_job(db, job, project, owner, text)
    assert outcome.kind == "artifact", outcome.error_code
    finalize_test_job(db, job)
    return outcome.version_id


def test_owner_publishes_and_public_reads_exact_version():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build(db, owner=owner, project=project)
        summary = builder_service.publish_app_version(db, project, vid)
        assert summary["published"] is True
        assert summary["published_version_id"] == vid
        assert summary["share_token"]
        assert summary["url"].endswith(summary["share_token"])

        # No-auth public read of index + asset (mock artifact shape).
        data, _media = builder_service.read_published_preview_file(
            db, summary["share_token"], ""
        )
        assert b"mock-build" in data
        js, _ = builder_service.read_published_preview_file(
            db, summary["share_token"], "assets/index.js"
        )
        assert b"mock bundle" in js


def test_newer_version_does_not_silently_replace_published():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        v1 = _build(db, owner=owner, project=project)
        summary = builder_service.publish_app_version(db, project, v1)
        token = summary["share_token"]
        js_v1, _ = builder_service.read_published_preview_file(db, token, "assets/index.js")

        v2 = _build(db, owner=owner, project=project, text='Change the title to "Airport Adventure"')
        assert v2 != v1
        db.refresh(project)
        assert project.published_app_version_id == v1  # unchanged by the build

        js_after, _ = builder_service.read_published_preview_file(db, token, "assets/index.js")
        assert js_after == js_v1  # still serving v1 bytes exactly

        # Explicit republish moves the pointer, preserving the share URL.
        summary2 = builder_service.publish_app_version(db, project, v2)
        assert summary2["published_version_id"] == v2
        assert summary2["share_token"] == token


def test_unpublish_immediately_revokes_public_access():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build(db, owner=owner, project=project)
        token = builder_service.publish_app_version(db, project, vid)["share_token"]
        summary = builder_service.unpublish_app(db, project)
        assert summary["published"] is False
        assert summary["share_token"] is None
        with pytest.raises(HTTPException) as ei:
            builder_service.read_published_preview_file(db, token, "")
        assert ei.value.status_code == 404


def test_publish_rejects_failed_nonexistent_and_cross_project_versions():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        # Failed version row (never built successfully).
        failed = StudioAppVersion(
            project_id=project.id, version_number=99, manifest_json="{}",
            template_version="vite-react-ts-1", artifact_key=None,
            build_status="failed", created_by=owner.id,
        )
        db.add(failed)
        db.commit()
        with pytest.raises(HTTPException) as ei:
            builder_service.publish_app_version(db, project, failed.id)
        assert ei.value.status_code == 409

        with pytest.raises(HTTPException) as ei:
            builder_service.publish_app_version(db, project, 999999)
        assert ei.value.status_code == 404

        _other_owner, other_project = _make_project(db)
        other_vid = _build(db, owner=_other_owner, project=other_project)
        with pytest.raises(HTTPException) as ei:
            builder_service.publish_app_version(db, project, other_vid)
        assert ei.value.status_code == 404


def test_public_read_fails_closed_for_invalid_token_and_traversal():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build(db, owner=owner, project=project)
        token = builder_service.publish_app_version(db, project, vid)["share_token"]

        with pytest.raises(HTTPException) as ei:
            builder_service.read_published_preview_file(db, "not-a-real-token", "")
        assert ei.value.status_code == 404

        with pytest.raises(HTTPException) as ei:
            builder_service.read_published_preview_file(db, token, "../secret")
        assert ei.value.status_code == 404

        with pytest.raises(HTTPException) as ei:
            builder_service.read_published_preview_file(db, "", "")
        assert ei.value.status_code == 404


def test_public_app_info_published_only():
    # T2-C learner-page bootstrap: routing facts only, fail-closed otherwise.
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build(db, owner=owner, project=project)
        summary = builder_service.publish_app_version(db, project, vid)
        info = builder_service.public_app_info(db, summary["share_token"])
        assert info["project_id"] == project.id
        assert info["published_version_id"] == vid

        with pytest.raises(HTTPException) as ei:
            builder_service.public_app_info(db, "no-such-token")
        assert ei.value.status_code == 404

        builder_service.unpublish_app(db, project)
        with pytest.raises(HTTPException) as ei:
            builder_service.public_app_info(db, summary["share_token"])
        assert ei.value.status_code == 404


async def test_router_publish_public_and_unpublish_flow(client):
    # End-to-end at HTTP level: owner publishes via API, learner reads with
    # no auth header, unpublish revokes. Uses a fresh signed-up owner.
    import secrets

    email = f"t2a-{secrets.token_hex(4)}@example.com"
    pw = secrets.token_urlsafe(16) + "A1!"
    r = await client.post("/api/v1/auth/signup", json={
        "name": "T2A Owner", "email": email, "password": pw, "role": "teacher"})
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    token = r.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == email))
        project = StudioProject(
            owner_id=owner.id, chat_session_id=f"t2a-{secrets.token_hex(4)}",
            title="T2A router", status="draft", kind="app",
        )
        db.add(project)
        db.commit()
        db.refresh(project)
        pid = project.id
        vid = _build(db, owner=owner, project=project)

    r = await client.post(f"/api/v1/studio/projects/{pid}/app/publish", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["published_version_id"] == vid
    share = body["share_token"]

    # Public read: no Authorization header at all.
    r = await client.get(f"/api/v1/studio/public/apps/{share}")
    assert r.status_code == 200, r.text
    assert "mock-build" in r.text
    assert "connect-src 'none'" in r.headers.get("content-security-policy", "")
    assert r.headers.get("x-content-type-options") == "nosniff"

    r = await client.post(f"/api/v1/studio/projects/{pid}/app/unpublish", headers=headers)
    assert r.status_code == 200, r.text
    r = await client.get(f"/api/v1/studio/public/apps/{share}")
    assert r.status_code == 404
