"""Per-surface usage tracking + independent daily ceilings (dual credentials).

Records real AgentRun rows for a fresh learner and verifies that Studio
(flow="studio") and Companion (flow="tutor") usage are counted and capped
independently, with legacy shared-ceiling fallback preserved.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.user import User
from app.services import observability

pytestmark = pytest.mark.anyio


def _learner_id(db, email: str) -> int:
    user = db.query(User).filter(User.email == email).one()
    return user.id


def _record(db, user_id: int, flow: str, *, billable: bool = True) -> None:
    observability.record_run(
        db, user_id=user_id, flow=flow, step="x", agent="x", billable=billable
    )


async def test_usage_is_counted_per_surface(client, monkeypatch):
    email = "dual-usage@test.io"
    await client.post(
        "/api/v1/auth/signup",
        json={
            "name": "dual user",
            "email": email,
            "password": "password123",
            "role": "learner",
        },
    )
    db = SessionLocal()
    try:
        uid = _learner_id(db, email)
        base_studio = observability.usage_today(db, uid, surface="studio")
        base_companion = observability.usage_today(db, uid, surface="companion")
        base_all = observability.usage_today(db, uid)
        _record(db, uid, "tutor")
        _record(db, uid, "tutor")
        _record(db, uid, "studio")
        _record(db, uid, "studio", billable=False)  # must not count
        assert observability.usage_today(db, uid, surface="companion") == base_companion + 2
        assert observability.usage_today(db, uid, surface="studio") == base_studio + 1
        assert observability.usage_today(db, uid) == base_all + 3
    finally:
        db.close()


async def test_independent_ceilings_do_not_block_other_surface(client, monkeypatch):
    email = "dual-ceil@test.io"
    await client.post(
        "/api/v1/auth/signup",
        json={
            "name": "ceil user",
            "email": email,
            "password": "password123",
            "role": "learner",
        },
    )
    db = SessionLocal()
    try:
        uid = _learner_id(db, email)
        monkeypatch.setattr(settings, "companion_max_daily_agent_calls", 1)
        monkeypatch.setattr(settings, "studio_max_daily_agent_calls", 100)
        _record(db, uid, "tutor")  # companion now at its limit of 1
        with pytest.raises(HTTPException) as err:
            observability.check_ceiling(db, uid, surface="companion")
        assert err.value.status_code == 429
        # Studio is unaffected by the exhausted Companion ceiling.
        observability.check_ceiling(db, uid, surface="studio")
        # And with a high Companion ceiling, the same usage passes.
        monkeypatch.setattr(settings, "companion_max_daily_agent_calls", 100)
        observability.check_ceiling(db, uid, surface="companion")
    finally:
        db.close()


async def test_legacy_shared_ceiling_applies_when_per_surface_unset(client, monkeypatch):
    email = "dual-legacy@test.io"
    await client.post(
        "/api/v1/auth/signup",
        json={
            "name": "legacy user",
            "email": email,
            "password": "password123",
            "role": "learner",
        },
    )
    db = SessionLocal()
    try:
        uid = _learner_id(db, email)
        monkeypatch.setattr(settings, "studio_max_daily_agent_calls", 0)
        monkeypatch.setattr(settings, "companion_max_daily_agent_calls", 0)
        monkeypatch.setattr(settings, "max_daily_agent_calls", 1)
        _record(db, uid, "studio")
        # Legacy behaviour: the shared ceiling counts ALL surfaces' usage,
        # so a Studio run also blocks Companion under the no-arg call,
        # while the per-surface legacy-fallback view for Companion only
        # counts Companion flows (0 here) and lets the call through until
        # its own limit is hit.
        with pytest.raises(HTTPException):
            observability.check_ceiling(db, uid)
        observability.check_ceiling(db, uid, surface="companion")
        with pytest.raises(HTTPException):
            observability.check_ceiling(db, uid, surface="studio")
    finally:
        db.close()


async def test_step_recorder_writes_surface_tagged_studio_rows(client):
    email = "dual-steps@test.io"
    await client.post(
        "/api/v1/auth/signup",
        json={
            "name": "steps user",
            "email": email,
            "password": "password123",
            "role": "learner",
        },
    )
    db = SessionLocal()
    try:
        uid = _learner_id(db, email)
        before = observability.usage_today(db, uid, surface="studio")
        record = observability.step_recorder(
            db, user_id=uid, flow="studio", surface="studio"
        )
        record(
            {
                "step": "plan",
                "agent": "planner",
                "status": "ok",
                "latency_ms": 5,
                "prompt_tokens": 10,
                "completion_tokens": 3,
                "billable": True,
            }
        )
        record(
            {
                "step": "verify",
                "agent": "verifier",
                "status": "passed",
                "latency_ms": 1,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "billable": False,
            }
        )
        assert observability.usage_today(db, uid, surface="studio") == before + 1
        with pytest.raises(ValueError):
            observability.step_recorder(db, user_id=uid, flow="x", surface="nope")
    finally:
        db.close()
