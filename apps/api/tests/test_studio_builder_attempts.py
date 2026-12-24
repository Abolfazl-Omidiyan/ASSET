"""Phase T2-B1: secure learner attempt reporting for published apps.

Authenticated learner + short-lived scoped capability -> idempotent,
unverified client-reported attempt records. Server-graded GameV2/mastery
paths are untouched: these scores never claim correctness.
"""

from __future__ import annotations

import os
import secrets

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models.studio_app import StudioAppAttempt
from app.models.user import User
from app.services.builder import service as builder_service
from tests.test_studio_builder_github import _make_project
from tests.test_studio_builder_publishing import _build

pytestmark = pytest.mark.anyio


def _learner(db, role="learner"):
    user = User(
        name="t2b1 learner", email=f"t2b1-{os.urandom(4).hex()}@test.io",
        role=role, password_hash="x",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _payload(key="attempt-key-0001", **over):
    base = {
        "idempotency_key": key,
        "completed": True,
        "client_score": 60,
        "client_max_score": 70,
        "payload": {"rounds_correct": 6, "rounds_total": 7},
    }
    base.update(over)
    return base


def _published_project(db):
    owner, project = _make_project(db)
    vid = _build(db, owner=owner, project=project)
    summary = builder_service.publish_app_version(db, project, vid)
    return owner, project, vid, summary["share_token"]


def test_authenticated_learner_submits_unverified_attempt():
    with SessionLocal() as db:
        _owner, project, vid, share = _published_project(db)
        learner = _learner(db)
        minted = builder_service.mint_attempt_token(db, project.id, learner)
        assert minted["version_id"] == vid

        result = builder_service.submit_app_attempt(
            db, share, learner, minted["attempt_token"], _payload()
        )
        assert result["status"] == "submitted_unverified"
        assert result["verification"] == "client_reported_unverified"
        assert result["version_id"] == vid
        assert result["client_score"] == 60
        assert result["deduplicated"] is False

        row = db.get(StudioAppAttempt, result["attempt_id"])
        assert row.learner_id == learner.id
        assert row.app_version_id == vid


def test_duplicate_submission_is_idempotent():
    with SessionLocal() as db:
        _owner, project, _vid, share = _published_project(db)
        learner = _learner(db)
        cap = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]
        first = builder_service.submit_app_attempt(db, share, learner, cap, _payload())
        second = builder_service.submit_app_attempt(db, share, learner, cap, _payload())
        assert second["attempt_id"] == first["attempt_id"]
        assert second["deduplicated"] is True
        count = db.scalar(
            select(func.count(StudioAppAttempt.id)).where(
                StudioAppAttempt.learner_id == learner.id
            )
        )
        assert count == 1


def test_missing_expired_and_tampered_capability_rejected():
    with SessionLocal() as db:
        _owner, project, _vid, share = _published_project(db)
        learner = _learner(db)
        cap = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]

        for bad_cap in ("", "garbage", cap[:-3] + "000"):
            with pytest.raises(HTTPException) as ei:
                builder_service.submit_app_attempt(db, share, learner, bad_cap, _payload())
            assert ei.value.status_code == 403

        expired = builder_service.mint_attempt_token(db, project.id, learner, ttl=-10)["attempt_token"]
        with pytest.raises(HTTPException) as ei:
            builder_service.submit_app_attempt(db, share, learner, expired, _payload())
        assert ei.value.status_code == 403


def test_cross_user_and_cross_project_capability_rejected():
    with SessionLocal() as db:
        _o1, project_a, _va, share_a = _published_project(db)
        _o2, _project_b, _vb, share_b = _published_project(db)
        learner_a = _learner(db)
        learner_b = _learner(db)

        cap_a = builder_service.mint_attempt_token(db, project_a.id, learner_a)["attempt_token"]
        # Another learner presenting A's capability: identity mismatch.
        with pytest.raises(HTTPException) as ei:
            builder_service.submit_app_attempt(db, share_a, learner_b, cap_a, _payload())
        assert ei.value.status_code == 403
        # A's capability presented against project B's share token.
        with pytest.raises(HTTPException) as ei:
            builder_service.submit_app_attempt(db, share_b, learner_a, cap_a, _payload())
        assert ei.value.status_code == 403


def test_unpublished_and_revoked_applications_fail_closed():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        learner = _learner(db)

        # Never published: minting fails closed.
        with pytest.raises(HTTPException) as ei:
            builder_service.mint_attempt_token(db, project.id, learner)
        assert ei.value.status_code == 404

        vid = _build(db, owner=owner, project=project)
        summary = builder_service.publish_app_version(db, project, vid)
        cap = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]
        builder_service.unpublish_app(db, project)

        with pytest.raises(HTTPException) as ei:
            builder_service.submit_app_attempt(db, summary["share_token"], learner, cap, _payload())
        assert ei.value.status_code == 404

        with pytest.raises(HTTPException) as ei:
            builder_service.submit_app_attempt(db, "no-such-token", learner, cap, _payload())
        assert ei.value.status_code == 404


def test_version_mismatch_after_republish_rejected():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        v1 = _build(db, owner=owner, project=project)
        summary = builder_service.publish_app_version(db, project, v1)
        learner = _learner(db)
        cap_v1 = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]

        v2 = _build(db, owner=owner, project=project, text='Change the title to "Airport Adventure"')
        builder_service.publish_app_version(db, project, v2)

        with pytest.raises(HTTPException) as ei:
            builder_service.submit_app_attempt(db, summary["share_token"], learner, cap_v1, _payload())
        assert ei.value.status_code == 409


def test_invalid_score_completion_and_oversized_payload_rejected():
    with SessionLocal() as db:
        _owner, project, _vid, share = _published_project(db)
        learner = _learner(db)
        cap = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]

        bad_payloads = [
            _payload(client_score=-1),
            _payload(client_score=71),          # exceeds client_max_score=70
            _payload(client_score=100001),
            _payload(completed=False),
            _payload(payload={"blob": "x" * 5000}),
            _payload(key="short"),
        ]
        for bad in bad_payloads:
            with pytest.raises(HTTPException) as ei:
                builder_service.submit_app_attempt(db, share, learner, cap, bad)
            assert ei.value.status_code == 422
        count = db.scalar(
            select(func.count(StudioAppAttempt.id)).where(
                StudioAppAttempt.learner_id == learner.id
            )
        )
        assert count == 0


async def test_router_mint_submit_and_auth_boundaries(client):
    # HTTP-level: mint requires auth; submit requires learner token +
    # capability; record is marked unverified.
    email = f"t2b1-{secrets.token_hex(4)}@example.com"
    pw = secrets.token_urlsafe(16) + "A1!"
    r = await client.post("/api/v1/auth/signup", json={
        "name": "T2B1 Learner", "email": email, "password": pw, "role": "learner"})
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    token = r.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    with SessionLocal() as db:
        _owner, project, _vid, share = _published_project(db)
        pid = project.id

    # Mint without auth → 401.
    r = await client.post(f"/api/v1/studio/projects/{pid}/app/attempt-token", json={})
    assert r.status_code == 401

    r = await client.post(f"/api/v1/studio/projects/{pid}/app/attempt-token", json={}, headers=headers)
    assert r.status_code == 200, r.text
    cap = r.json()["attempt_token"]

    # Submit without capability header → 403.
    r = await client.post(f"/api/v1/studio/public/apps/{share}/attempts",
                          json=_payload(), headers=headers)
    assert r.status_code == 403

    r = await client.post(f"/api/v1/studio/public/apps/{share}/attempts",
                          json=_payload(),
                          headers={**headers, "X-Attempt-Token": cap})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["verification"] == "client_reported_unverified"
    assert body["status"] == "submitted_unverified"

    # Extra/forbidden fields rejected by schema.
    r = await client.post(f"/api/v1/studio/public/apps/{share}/attempts",
                          json={**_payload(key="attempt-key-0002"), "is_correct": True},
                          headers={**headers, "X-Attempt-Token": cap})
    assert r.status_code == 422
