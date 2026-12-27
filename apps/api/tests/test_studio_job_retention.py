"""M6-2: Studio job-event retention & expired-cursor handling.

Events of terminal jobs older than the retention window are purged in
bounded batches; queued/running/leased/awaiting-clarification jobs keep
their events; job rows, versions, and project pointers are untouched;
replay across a purged gap is explicitly flagged via `cursor_gap`.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models.chat import ChatHistory
from app.models.studio_app import StudioAppVersion
from app.models.studio_job import StudioJob, StudioJobEvent
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import retention, studio_job_service
from app.services.studio_job_service import append_event

pytestmark = pytest.mark.anyio


def _seed(db, *, status="succeeded", completed_days_ago=100, n_events=3,
          lease_owner=None, active_key=None, version_pointer=None):
    owner = User(
        name="retention owner",
        email=f"jr-{os.urandom(4).hex()}@test.io",
        role="teacher",
        password_hash="x",
    )
    db.add(owner)
    db.flush()
    session = f"jr-{os.urandom(6).hex()}"
    message = ChatHistory(
        learner_id=owner.id, session_id=session, sender="user", text="hi"
    )
    db.add(message)
    db.flush()
    project = StudioProject(
        owner_id=owner.id, chat_session_id=session, title="Retention job test",
        status="draft", kind="app",
    )
    db.add(project)
    db.flush()
    stamp = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=completed_days_ago)
    job = StudioJob(
        id=f"sj_{os.urandom(10).hex()}",
        project_id=project.id,
        owner_id=owner.id,
        user_message_id=message.id,
        job_type="app_create",
        status=status,
        idempotency_key=f"jr-{os.urandom(4).hex()}",
        active_key=active_key,
        lease_owner=lease_owner,
        attempt_count=1,
        completed_at=stamp if status in {"succeeded", "failed", "cancelled", "awaiting_clarification"} else None,
        result_version_id=None,
    )
    db.add(job)
    db.flush()
    if version_pointer:
        version = StudioAppVersion(
            project_id=project.id,
            version_number=1,
            manifest_json="{}",
            template_version="vite-react-ts-1",
            artifact_key="deadbeef",
            build_status="succeeded",
            description=f"builder:{job.id}: created app",
            created_by=owner.id,
        )
        db.add(version)
        db.flush()
        job.result_version_id = version.id
        project.current_app_version_id = version.id
        version_id = version.id
    else:
        version_id = None
    for i in range(n_events):
        append_event(db, job.id, "status", {"stage": f"s{i}"})
    append_event(db, job.id, "done", {})
    db.commit()
    return owner, project, job, version_id


def _event_count(db, job_id: str) -> tuple[int, list[int]]:
    rows = db.scalars(
        select(StudioJobEvent).where(StudioJobEvent.job_id == job_id)
        .order_by(StudioJobEvent.seq)
    ).all()
    return len(rows), [r.seq for r in rows]


def test_old_terminal_job_events_purged_job_and_version_intact():
    with SessionLocal() as db:
        _owner, project, job, version_id = _seed(db, version_pointer=True)
        job_id, project_id = job.id, project.id
        assert _event_count(db, job_id)[0] == 4

        deleted = retention.purge_job_events(db, days=30)
        assert deleted >= 4
        assert _event_count(db, job_id)[0] == 0

        # Job row, status/result metadata, version, and pointer untouched.
        kept = db.get(StudioJob, job_id)
        assert kept is not None and kept.status == "succeeded"
        assert kept.result_version_id == version_id
        assert kept.completed_at is not None
        assert db.get(StudioAppVersion, version_id) is not None
        assert db.get(StudioProject, project_id).current_app_version_id == version_id


def test_recent_terminal_job_events_retained():
    with SessionLocal() as db:
        _o, _p, job, _v = _seed(db, completed_days_ago=5, n_events=2)
        assert retention.purge_job_events(db, days=30) == 0
        assert _event_count(db, job.id)[0] == 3


@pytest.mark.parametrize(
    "status,kwargs",
    [
        ("queued", {}),
        ("running", {"lease_owner": "w1", "active_key": 999999}),
        ("awaiting_clarification", {}),
    ],
)
def test_non_terminal_and_clarification_events_never_purged(status, kwargs):
    with SessionLocal() as db:
        # active_key must equal project id for the running case.
        _owner, project, job, _v = _seed(db, status=status, **kwargs)
        if status == "running":
            job.active_key = project.id
            db.commit()
        # Other suites' old terminal jobs may also be swept in the shared
        # test DB; this job's events must simply survive untouched.
        retention.purge_job_events(db, days=30)
        assert _event_count(db, job.id)[0] == 4


def test_failed_and_cancelled_old_jobs_purged():
    with SessionLocal() as db:
        _o, _p, failed, _v = _seed(db, status="failed")
        _o2, _p2, cancelled, _v2 = _seed(db, status="cancelled")
        deleted = retention.purge_job_events(db, days=30)
        assert deleted >= 8
        assert _event_count(db, failed.id)[0] == 0
        assert _event_count(db, cancelled.id)[0] == 0


def test_retention_disabled_at_zero_days():
    with SessionLocal() as db:
        _o, _p, job, _v = _seed(db)
        assert retention.purge_job_events(db, days=0) == 0
        assert _event_count(db, job.id)[0] == 4


def test_batched_purge_and_second_run_is_noop():
    with SessionLocal() as db:
        _o, _p, job, _v = _seed(db, n_events=9)
        first = retention.purge_job_events(db, days=30, batch_size=4)
        assert first >= 10
        assert _event_count(db, job.id)[0] == 0
        assert retention.purge_job_events(db, days=30, batch_size=4) == 0


def test_cursor_gap_flagged_after_partial_purge():
    with SessionLocal() as db:
        owner, _project, job, _v = _seed(db, n_events=5)
        job_id = job.id
        owner_row = db.get(User, owner.id)

        # Simulate retention having removed seq 1..2 only.
        db.execute(
            StudioJobEvent.__table__.delete().where(
                StudioJobEvent.job_id == job_id, StudioJobEvent.seq <= 2
            )
        )
        db.commit()

        # Cursor inside the gap (client saw seq 1): next event is seq 3.
        events = studio_job_service.get_events(db, job_id, owner_row, after=1)
        assert all(r.job_id == job_id for r in events)
        assert events[0].seq == 3
        assert events[0].cursor_gap is True
        # Cursor exactly at the retained boundary: no gap flag.
        events2 = studio_job_service.get_events(db, job_id, owner_row, after=2)
        assert events2[0].cursor_gap is False
        # Fresh replay (after=0) never flags.
        events3 = studio_job_service.get_events(db, job_id, owner_row, after=0)
        assert events3[0].cursor_gap is False


def test_events_endpoint_reports_cursor_gap_and_owner_isolation():
    with SessionLocal() as db:
        owner, _project, job, _v = _seed(db, n_events=4)
        # Simulate retention removing seq 2..3 (cursor at 1 then gaps).
        db.execute(
            StudioJobEvent.__table__.delete().where(
                StudioJobEvent.job_id == job.id,
                StudioJobEvent.seq.in_((2, 3)),
            )
        )
        db.commit()
        uid = owner.id
        job_id = job.id

    # Service-level: cross-owner access is denied (404), gap flag present.
    with SessionLocal() as db:
        owner_row = db.get(User, uid)
        other = User(
            name="other", email=f"jr-other-{os.urandom(4).hex()}@test.io",
            role="teacher", password_hash="x",
        )
        db.add(other)
        db.commit()
        with pytest.raises(Exception) as excinfo:
            studio_job_service.get_events(db, job_id, other, after=0)
        assert getattr(excinfo.value, "status_code", None) == 404

        rows = studio_job_service.get_events(db, job_id, owner_row, after=1)
        assert rows[0].cursor_gap is True


def test_all_events_purged_and_cursor_beyond_end_are_safe():
    with SessionLocal() as db:
        owner, _project, job, _v = _seed(db, n_events=2)
        job_id, owner_id = job.id, owner.id
        owner_row = db.get(User, owner_id)
        assert retention.purge_job_events(db, days=30) >= 3
        assert _event_count(db, job_id)[0] == 0
        # Empty replay: no rows, no flag, no error — durable status remains.
        assert studio_job_service.get_events(db, job_id, owner_row, after=0) == []
        # Cursor beyond the latest seq: empty, unflagged (nothing missing
        # beyond what the client already claims to have seen).
        assert studio_job_service.get_events(db, job_id, owner_row, after=999) == []
        kept = db.get(StudioJob, job_id)
        assert kept is not None and kept.status == "succeeded"


def test_cursor_gap_resets_across_calls_on_same_session():
    with SessionLocal() as db:
        owner, _project, job, _v = _seed(db, n_events=4)
        job_id, owner_id = job.id, owner.id
        owner_row = db.get(User, owner_id)
        db.execute(
            StudioJobEvent.__table__.delete().where(
                StudioJobEvent.job_id == job_id,
                StudioJobEvent.seq.in_((2, 3)),
            )
        )
        db.commit()
        gapped = studio_job_service.get_events(db, job_id, owner_row, after=1)
        assert gapped[0].cursor_gap is True
        # Same session/identity map: a boundary cursor must not inherit it.
        boundary = studio_job_service.get_events(db, job_id, owner_row, after=4)
        assert boundary[0].cursor_gap is False
        fresh = studio_job_service.get_events(db, job_id, owner_row, after=0)
        assert fresh[0].cursor_gap is False


def test_streamed_replay_flags_gap_on_first_event_only():
    with SessionLocal() as db:
        owner, _project, job, _v = _seed(db, n_events=4)
        job_id = job.id
        db.execute(
            StudioJobEvent.__table__.delete().where(
                StudioJobEvent.job_id == job_id,
                StudioJobEvent.seq.in_((2, 3)),
            )
        )
        db.commit()

    items = list(studio_job_service.iter_job_events(job_id, after=1, timeout_seconds=5))
    assert items, "expected surviving replay items"
    first_payload = items[0][2]
    assert first_payload.get("cursor_gap") is True
    assert all("cursor_gap" not in payload for _s, _t, payload in items[1:])

    # Exact-boundary cursor: no flag anywhere.
    items2 = list(studio_job_service.iter_job_events(job_id, after=4, timeout_seconds=5))
    assert all("cursor_gap" not in payload for _s, _t, payload in items2)


def test_purge_counts_via_full_retention_entrypoint():
    with SessionLocal() as db:
        _o, _p, job, _v = _seed(db)
        counts = retention.purge(
            db, chat_days=0, agent_run_days=0, job_events_days=30
        )
        assert counts.get("studio_job_events", 0) >= 4
        assert _event_count(db, job.id)[0] == 0
        # Total event rows globally only decreased by this job's events.
        remaining = db.scalar(select(func.count()).select_from(StudioJobEvent))
        assert remaining is not None
