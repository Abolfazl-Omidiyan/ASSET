"""Phase 4A: durable AI Studio jobs, replay and recovery."""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from app.agents import orchestrator, planner
from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.verifier import VerificationResult
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.chat import ChatHistory
from app.models.content import ContentModule
from app.models.studio_job import StudioJob, StudioJobEvent
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.services import (
    chat_service,
    content_service,
    studio_job_service,
    version_service,
)

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _outcome() -> PipelineOutcome:
    artifact = {
        "type": "quiz",
        "title": "Durable artifact",
        "questions": [
            {
                "id": "1",
                "question": "Pick one",
                "options": ["a", "b"],
                "answer": "a",
            }
        ],
    }
    payload = AgentPayload(
        title="Durable artifact",
        text_response="body",
        questions=[],
        artifact=artifact,
    )
    return PipelineOutcome(
        payload=payload,
        plan=ModulePlan(title="Durable plan"),
        verification=VerificationResult(
            score=0.9, passed=True, issues=[], repaired=False, payload=payload
        ),
        confidence=0.9,
        status="verified",
        issues=[],
        steps=1,
    )


def _patch_generation(monkeypatch) -> None:
    from app.schemas.requirements import GenerationBrief

    brief = GenerationBrief(
        title="Durable app",
        original_request="Make a durable quiz",
        module_type="quiz",
        proficiency_level="Intermediate",
        status="ready",
    )
    monkeypatch.setattr(planner, "analyze_requirements", lambda **_: brief)
    monkeypatch.setattr(orchestrator, "build_module", lambda **_: _outcome())


async def _create_project(client, token: str, title: str) -> dict:
    res = await client.post(
        f"{API}/studio/projects",
        headers=_headers(token),
        json={"title": title},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _wait_job(job_id: str, timeout: float = 10.0) -> StudioJob:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with SessionLocal() as db:
            job = db.get(StudioJob, job_id)
            if job is not None and job.status in {
                "succeeded",
                "failed",
                "awaiting_clarification",
                "cancelled",
            }:
                return job
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish")


async def test_idempotent_submission_and_event_replay(
    client, teacher_token, monkeypatch
):
    _patch_generation(monkeypatch)
    project = await _create_project(client, teacher_token, "Idempotent project")
    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        owner = db.get(User, row.owner_id)
        first, created = studio_job_service.create_or_get_job(
            db, row, owner, "Make a quiz", "same-key-123"
        )
        second, created_again = studio_job_service.create_or_get_job(
            db, row, owner, "Make a quiz", "same-key-123"
        )
        assert created is True
        assert created_again is False
        assert first.id == second.id
        job_id = first.id
    finished = _wait_job(job_id)
    assert finished.status == "succeeded"

    with SessionLocal() as db:
        count = (
            db.query(ChatHistory)
            .filter_by(
                session_id=project["chat_session_id"],
                sender="user",
                text="Make a quiz",
            )
            .count()
        )
        assert count == 1

    events = await client.get(
        f"{API}/studio/jobs/{job_id}/events",
        headers=_headers(teacher_token),
    )
    assert events.status_code == 200
    rows = events.json()
    assert [row["seq"] for row in rows] == sorted(row["seq"] for row in rows)
    assert rows[-1]["event_type"] == "done"
    after = rows[1]["seq"]
    replay = await client.post(
        f"{API}/studio/jobs/{job_id}/stream",
        headers={**_headers(teacher_token), "Last-Event-ID": f"{job_id}:{after}"},
    )
    assert replay.status_code == 200
    ids = [
        int(line[4:].rsplit(":", 1)[1])
        for line in replay.text.splitlines()
        if line.startswith("id: ")
    ]
    assert ids
    assert all(seq > after for seq in ids)


async def test_cross_worker_claim_is_single_winner(client, teacher_token):
    project = await _create_project(client, teacher_token, "Claim project")
    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        owner = db.get(User, row.owner_id)
        message = chat_service.add_message(
            db, owner.id, row.chat_session_id, "user", "claim me"
        )
        job = StudioJob(
            id="sj_claim_test",
            project_id=row.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="initial_generation",
            status="queued",
            idempotency_key="claim-key",
            active_key=row.id,
            attempt_count=0,
        )
        db.add(job)
        db.commit()

    with SessionLocal() as db1, SessionLocal() as db2:
        claimed1 = studio_job_service._claim_job(db1, "sj_claim_test", "worker-a")
        claimed2 = studio_job_service._claim_job(db2, "sj_claim_test", "worker-b")
    assert [claimed1 is not None, claimed2 is not None].count(True) == 1


async def test_recovery_processes_queued_job(
    client, teacher_token, monkeypatch
):
    _patch_generation(monkeypatch)
    project = await _create_project(client, teacher_token, "Recovery project")
    original_start = studio_job_service.start_job_thread
    monkeypatch.setattr(studio_job_service, "start_job_thread", lambda job_id: None)
    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        owner = db.get(User, row.owner_id)
        job, _ = studio_job_service.create_or_get_job(
            db, row, owner, "Recover this quiz", "recovery-key"
        )
        job_id = job.id
    monkeypatch.setattr(studio_job_service, "start_job_thread", original_start)
    studio_job_service.recover_jobs()
    assert _wait_job(job_id).status == "succeeded"


async def test_expired_lease_is_reclaimed_but_fresh_lease_is_owned(
    client, teacher_token
):
    project = await _create_project(client, teacher_token, "Lease project")
    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        owner = db.get(User, row.owner_id)
        message = chat_service.add_message(
            db, owner.id, row.chat_session_id, "user", "lease me"
        )
        job = StudioJob(
            id="sj_lease_test",
            project_id=row.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="initial_generation",
            status="running",
            idempotency_key="lease-key",
            active_key=row.id,
            attempt_count=1,
            lease_owner="dead-worker",
            lease_expires_at=studio_job_service._utcnow() - timedelta(seconds=5),
        )
        db.add(job)
        db.commit()

    with SessionLocal() as db:
        reclaimed = studio_job_service._claim_job(db, "sj_lease_test", "live-worker")
    assert reclaimed is not None
    assert reclaimed.lease_owner == "live-worker"
    assert reclaimed.attempt_count == 2

    with SessionLocal() as db:
        assert studio_job_service._claim_job(db, "sj_lease_test", "other-worker") is None


async def test_worker_crash_marks_job_failed_and_terminates_stream(
    client, teacher_token, monkeypatch
):
    project = await _create_project(client, teacher_token, "Crash project")
    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        owner = db.get(User, row.owner_id)
        message = chat_service.add_message(
            db, owner.id, row.chat_session_id, "user", "crash"
        )
        job = StudioJob(
            id="sj_crash_test",
            project_id=row.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="initial_generation",
            status="queued",
            idempotency_key="crash-key",
            active_key=row.id,
            attempt_count=0,
        )
        db.add(job)
        db.commit()

    monkeypatch.setattr(
        studio_job_service,
        "_execute_job",
        lambda job_id, worker_id: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    studio_job_service._run_job_thread("sj_crash_test")

    with SessionLocal() as db:
        job = db.get(StudioJob, "sj_crash_test")
        assert job.status == "failed"
        assert job.error_code == "worker_crashed"
        events = db.query(StudioJobEvent).filter_by(job_id=job.id).all()
        assert any(event.event_type == "error" for event in events)
        assert any(event.event_type == "done" for event in events)


async def test_heartbeat_renewal_respects_worker_ownership(
    client, teacher_token
):
    project = await _create_project(client, teacher_token, "Heartbeat project")
    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        owner = db.get(User, row.owner_id)
        message = chat_service.add_message(
            db, owner.id, row.chat_session_id, "user", "heartbeat"
        )
        job = StudioJob(
            id="sj_heartbeat_test",
            project_id=row.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="initial_generation",
            status="running",
            idempotency_key="heartbeat-key",
            active_key=row.id,
            attempt_count=1,
            lease_owner="worker-a",
            lease_expires_at=studio_job_service._utcnow() + timedelta(seconds=30),
        )
        db.add(job)
        db.commit()
        old_expiry = job.lease_expires_at

    with SessionLocal() as db:
        assert studio_job_service._renew_lease(db, "sj_heartbeat_test", "worker-a") is True
    with SessionLocal() as db:
        renewed = db.get(StudioJob, "sj_heartbeat_test")
        assert renewed.lease_expires_at > old_expiry

    with SessionLocal() as db:
        assert studio_job_service._renew_lease(db, "sj_heartbeat_test", "worker-b") is False
        assert studio_job_service._claim_job(db, "sj_heartbeat_test", "worker-b") is None

    with SessionLocal() as db:
        job = db.get(StudioJob, "sj_heartbeat_test")
        job.lease_expires_at = studio_job_service._utcnow() - timedelta(seconds=1)
        db.commit()

    with SessionLocal() as db:
        reclaimed = studio_job_service._claim_job(db, "sj_heartbeat_test", "worker-b")
    assert reclaimed is not None
    assert reclaimed.lease_owner == "worker-b"


@pytest.mark.skipif(
    settings.is_sqlite,
    reason="PostgreSQL-specific concurrent claim behavior",
)
def test_postgres_concurrent_claims_have_one_winner():
    suffix = uuid.uuid4().hex[:10]
    with SessionLocal() as db:
        owner = User(
            name="pg claim",
            email=f"pg_claim_{suffix}@x.io",
            role="teacher",
            password_hash="x",
        )
        db.add(owner)
        db.flush()
        project = StudioProject(
            owner_id=owner.id,
            chat_session_id=f"pg_claim_{suffix}",
            title="PG claim",
            status="active",
        )
        db.add(project)
        db.flush()
        message = ChatHistory(
            learner_id=owner.id,
            session_id=project.chat_session_id,
            sender="user",
            text="claim",
        )
        db.add(message)
        db.flush()
        job = StudioJob(
            id="sj_pg_concurrent_claim",
            project_id=project.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="initial_generation",
            status="queued",
            idempotency_key="pg-claim-key",
            active_key=project.id,
            attempt_count=0,
        )
        db.add(job)
        db.commit()

    barrier = threading.Barrier(2)

    def claim(worker: str):
        with SessionLocal() as db:
            barrier.wait(timeout=10)
            return studio_job_service._claim_job(
                db, "sj_pg_concurrent_claim", worker
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [
            future.result()
            for future in (pool.submit(claim, "worker-a"), pool.submit(claim, "worker-b"))
        ]
    assert sum(result is not None for result in results) == 1


async def test_sse_stream_emits_heartbeat_pings_while_job_runs(
    client, teacher_token, monkeypatch
):
    """Worker silence must produce SSE comment pings (client watchdog liveness)."""
    import json as _json

    from app.api.v1.routers import studio as studio_router

    project = await _create_project(client, teacher_token, "Heartbeat project")
    monkeypatch.setattr(studio_job_service, "start_job_thread", lambda job_id: None)

    def slow_events(job_id, after=0):
        time.sleep(0.25)
        yield (1, "status", {"stage": "accepted", "text": "queued"})
        time.sleep(0.25)
        yield (2, "done", {})

    monkeypatch.setattr(studio_job_service, "iter_job_events", slow_events)
    monkeypatch.setattr(studio_router, "_STREAM_PING_SECONDS", 0.05)

    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "ping me"},
    )
    assert res.status_code == 200, res.text
    # Comment frames precede real events while the producer is blocked.
    assert res.text.index(": ping") < res.text.index("event: status")
    assert ": ping\n\n" in res.text
    names = []
    for frame in res.text.split("\n\n"):
        name = ""
        data = ""
        for line in frame.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data += line[5:].strip()
        if name and data:
            names.append(name)
            _json.loads(data)
    assert names == ["status", "done"]


async def test_event_stream_ensures_worker_started(
    client, teacher_token, monkeypatch
):
    project = await _create_project(client, teacher_token, "Self-heal project")
    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        owner = db.get(User, row.owner_id)
        message = chat_service.add_message(
            db, owner.id, row.chat_session_id, "user", "self-heal"
        )
        job = StudioJob(
            id="sj_stream_selfheal",
            project_id=row.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="initial_generation",
            status="succeeded",
            idempotency_key="selfheal-key",
            active_key=None,
            attempt_count=1,
        )
        db.add(job)
        db.flush()
        studio_job_service.append_event(
            db,
            job.id,
            "status",
            {"stage": "accepted"},
            commit=True,
        )

    starts: list[str] = []
    monkeypatch.setattr(
        studio_job_service,
        "start_job_thread",
        lambda job_id: starts.append(job_id),
    )
    events = list(
        studio_job_service.iter_job_events(
            "sj_stream_selfheal", timeout_seconds=1
        )
    )
    assert starts == ["sj_stream_selfheal"]
    assert events[0][1] == "status"


async def test_stale_revision_does_not_overwrite_current_version(
    client, teacher_token
):
    with SessionLocal() as db:
        owner = db.query(User).filter_by(email="teacher@test.io").one()
        module = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt="stale base",
            module_type="quiz",
            level="Intermediate",
            payload=AgentPayload(
                title="Stale base",
                text_response="body",
                questions=[],
                artifact={"type": "quiz", "title": "Stale base", "questions": []},
            ),
            status="pending",
            artifact={"type": "quiz", "title": "Stale base", "questions": []},
        )
        module_id = module.id
        stale_base = module.current_version_id
        newer = version_service.create_version(
            db,
            module_id,
            '{"type":"quiz","title":"Newer","questions":[]}',
            description="newer version",
            created_by=owner.id,
        )
        newer_id = newer.id
        message = chat_service.add_message(
            db, owner.id, "stale_revision_session", "user", "change it"
        )
        project = StudioProject(
            owner_id=owner.id,
            content_module_id=module_id,
            chat_session_id="stale_revision_session",
            title="Stale project",
            status="active",
        )
        db.add(project)
        db.flush()
        job = StudioJob(
            id="sj_stale_revision",
            project_id=project.id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type="revision",
            status="running",
            idempotency_key="stale-key",
            active_key=None,
            base_module_id=module_id,
            base_version_id=stale_base,
            attempt_count=1,
            lease_owner="worker-stale",
            lease_expires_at=studio_job_service._utcnow(),
        )
        db.add(job)
        db.commit()

    studio_job_service._execute_job("sj_stale_revision", "worker-stale")
    with SessionLocal() as db:
        job = db.get(StudioJob, "sj_stale_revision")
        module = db.get(ContentModule, module_id)
        assert job.status == "failed"
        assert job.error_code == "stale_revision"
        assert module.current_version_id == newer_id
