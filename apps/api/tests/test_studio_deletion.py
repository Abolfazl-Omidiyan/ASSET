"""Phase 5C.4: Studio project deletion and account erasure with dependents.

Regression coverage for the staging HTTP 500s where durable ``StudioJob``
rows (RESTRICT FK to the project) blocked project deletion, and Studio /
assessment / content-job dependents blocked account erasure on PostgreSQL.
Runs on every backend (SQLite locally, PostgreSQL in CI) because deletion
ordering must be FK-safe on both.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.assessment_attempt import AssessmentAttempt
from app.models.chat import ChatHistory
from app.models.chat_attachment import ChatAttachment
from app.models.content import ContentModule
from app.models.content_job import ContentJob
from app.models.content_version import ContentModuleVersion
from app.models.iteration import FeedbackEvent, PromptVersion
from app.models.studio_job import StudioJob, StudioJobEvent
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.services import (
    account_service,
    content_service,
    publishing_service,
    retention,
    studio_job_service,
    version_service,
)

API = "/api/v1"
pytestmark = pytest.mark.anyio


async def _signup_and_login(client, email: str, role: str = "teacher") -> str:
    await client.post(
        f"{API}/auth/signup",
        json={"name": role, "email": email, "password": "password123", "role": role},
    )
    res = await client.post(
        f"{API}/auth/login", json={"email": email, "password": "password123"}
    )
    return res.json()["tokens"]["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _uid(email: str) -> int:
    with SessionLocal() as db:
        return int(db.scalar(select(User.id).where(User.email == email)))


def _module_published(owner_email: str, title: str) -> int:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt=f"studio {title}",
            module_type="flashcard",
            level="Intermediate",
            payload=AgentPayload(
                title=title,
                text_response="body",
                questions=[],
                artifact={"type": "flashcard", "title": title, "cards": []},
            ),
            status="pending",
            artifact={"type": "flashcard", "title": title, "cards": []},
        )
        publishing_service.publish(db, created.id, owner)
        return created.id


def _seed_job(
    owner_email: str,
    project_id: int,
    session_id: str,
    *,
    status: str,
    active_key: int | None,
    job_type: str = "initial_generation",
) -> str:
    job_id = f"sj_del_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        message = ChatHistory(
            learner_id=owner.id,
            session_id=session_id,
            sender="user",
            text="please generate",
        )
        db.add(message)
        db.flush()
        job = StudioJob(
            id=job_id,
            project_id=project_id,
            owner_id=owner.id,
            user_message_id=message.id,
            job_type=job_type,
            status=status,
            idempotency_key=f"del-{uuid.uuid4().hex[:12]}",
            active_key=active_key,
            attempt_count=1,
        )
        db.add(job)
        db.flush()
        db.add(
            StudioJobEvent(
                job_id=job_id,
                seq=1,
                event_type="status",
                payload_json=json.dumps({"stage": "accepted"}),
            )
        )
        db.commit()
    return job_id


async def _project_with_module(
    client, token: str, owner_email: str, title: str, session_id: str
) -> tuple[int, int]:
    module_id = _module_published(owner_email, title)
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        db.add(
            ChatHistory(
                learner_id=owner.id, session_id=session_id, sender="user", text="hello"
            )
        )
        db.commit()
    created = await client.post(
        f"{API}/studio/projects",
        headers=_headers(token),
        json={"title": title, "content_module_id": module_id, "chat_session_id": session_id},
    )
    assert created.status_code == 201, created.text
    return created.json()["id"], module_id


async def test_delete_project_with_terminal_jobs_preserves_module_and_chat(client, teacher_token):
    h = _headers(teacher_token)
    project_id, module_id = await _project_with_module(
        client, teacher_token, "teacher@test.io", "Deletable module", "del-session-1"
    )
    done_job = _seed_job(
        "teacher@test.io", project_id, "del-session-1", status="succeeded", active_key=None
    )
    failed_job = _seed_job(
        "teacher@test.io",
        project_id,
        "del-session-1",
        status="failed",
        active_key=None,
        job_type="revision",
    )

    deleted = await client.delete(f"{API}/studio/projects/{project_id}", headers=h)
    assert deleted.status_code == 204, deleted.text

    with SessionLocal() as db:
        assert db.get(StudioProject, project_id) is None
        assert db.get(StudioJob, done_job) is None
        assert db.get(StudioJob, failed_job) is None
        assert db.scalar(select(StudioJobEvent).where(StudioJobEvent.job_id == done_job)) is None
        module = db.get(ContentModule, module_id)
        assert module is not None and module.status == "published"
        assert (
            db.query(ChatHistory).filter(ChatHistory.session_id == "del-session-1").count() >= 1
        )

    # Idempotent surface: a second delete is the same controlled 404.
    again = await client.delete(f"{API}/studio/projects/{project_id}", headers=h)
    assert again.status_code == 404


async def test_delete_project_with_active_job_conflicts_and_preserves_all(client, teacher_token):
    h = _headers(teacher_token)
    project_id, module_id = await _project_with_module(
        client, teacher_token, "teacher@test.io", "Active module", "del-session-2"
    )
    active_job = _seed_job(
        "teacher@test.io", project_id, "del-session-2", status="queued", active_key=project_id
    )

    deleted = await client.delete(f"{API}/studio/projects/{project_id}", headers=h)
    assert deleted.status_code == 409, deleted.text

    with SessionLocal() as db:
        assert db.get(StudioProject, project_id) is not None
        assert db.get(StudioJob, active_job) is not None
        assert db.get(ContentModule, module_id) is not None


async def test_delete_project_other_owner_gets_404(client, teacher_token):
    project_id, _ = await _project_with_module(
        client, teacher_token, "teacher@test.io", "Private module", "del-session-3"
    )
    other = await _signup_and_login(client, "del-other@test.io", "learner")
    deleted = await client.delete(
        f"{API}/studio/projects/{project_id}", headers=_headers(other)
    )
    assert deleted.status_code == 404
    with SessionLocal() as db:
        assert db.get(StudioProject, project_id) is not None


async def test_erase_teacher_with_studio_dependents(client, teacher_token):
    email = "erase-studio@test.io"
    token = await _signup_and_login(client, email)
    project_id, module_id = await _project_with_module(
        client, token, email, "Erased module", "del-session-4"
    )
    done_job = _seed_job(email, project_id, "del-session-4", status="succeeded", active_key=None)
    _seed_job(email, project_id, "del-session-4", status="failed", active_key=None, job_type="revision")
    uid = _uid(email)
    with SessionLocal() as db:
        message_id = int(
            db.scalar(
                select(ChatHistory.id)
                .where(ChatHistory.session_id == "del-session-4")
                .order_by(ChatHistory.id)
                .limit(1)
            )
        )
        db.add(
            ChatAttachment(
                message_id=message_id, learner_id=uid, name="note.txt", mime="text/plain", data="x"
            )
        )
        db.add(FeedbackEvent(learner_id=uid, kind="thumb_up"))
        db.commit()

    # Another teacher's project/module must survive the erasure untouched.
    other_project_id, other_module_id = await _project_with_module(
        client, teacher_token, "teacher@test.io", "Surviving module", "del-session-5"
    )
    with SessionLocal() as db:
        # Records that merely credit the erasing user must survive anonymized.
        db.add(
            PromptVersion(key="del-test-prompt", template="hello", created_by=uid)
        )
        credited_version = version_service.create_version(
            db,
            other_module_id,
            json.dumps({"type": "flashcard", "title": "Other v2", "cards": []}),
            description="credited version",
            created_by=uid,
        )
        credited_version_id = credited_version.id
        db.commit()

    res = await client.delete(f"{API}/users/me", headers=_headers(token))
    assert res.status_code == 200, res.text
    erased = res.json()["erased"]
    assert erased["studio_projects"] >= 1, erased
    assert erased["studio_jobs"] >= 2, erased
    assert erased["user"] == 1

    with SessionLocal() as db:
        assert db.get(User, uid) is None
        assert db.get(StudioProject, project_id) is None
        assert db.get(StudioJob, done_job) is None
        assert db.scalar(select(StudioJobEvent).where(StudioJobEvent.job_id == done_job)) is None
        assert db.get(ContentModule, module_id) is None
        assert db.scalar(select(ChatHistory).where(ChatHistory.learner_id == uid)) is None
        assert db.scalar(select(ChatAttachment).where(ChatAttachment.learner_id == uid)) is None
        assert db.scalar(select(FeedbackEvent).where(FeedbackEvent.learner_id == uid)) is None
        assert db.get(StudioProject, other_project_id) is not None
        assert db.get(ContentModule, other_module_id) is not None
        prompt = db.scalar(
            select(PromptVersion).where(PromptVersion.key == "del-test-prompt")
        )
        assert prompt is not None and prompt.created_by is None
        credited = db.get(ContentModuleVersion, credited_version_id)
        assert credited is not None and credited.created_by is None


async def test_erase_with_active_studio_job_conflicts(client, teacher_token):
    email = "erase-active@test.io"
    token = await _signup_and_login(client, email)
    project_id, _ = await _project_with_module(
        client, token, email, "Active erase module", "del-session-6"
    )
    _seed_job(email, project_id, "del-session-6", status="running", active_key=project_id)
    uid = _uid(email)

    res = await client.delete(f"{API}/users/me", headers=_headers(token))
    assert res.status_code == 409, res.text

    with SessionLocal() as db:
        assert db.get(User, uid) is not None
        assert db.get(StudioProject, project_id) is not None


async def test_erase_with_assessment_attempts_and_content_job(client, teacher_token):
    email = "erase-attempts@test.io"
    token = await _signup_and_login(client, email)
    uid = _uid(email)
    own_module_id = _module_published(email, "Attempted own module")

    learner_email = "erase-attempts-learner@test.io"
    await _signup_and_login(client, learner_email, "learner")
    learner_uid = _uid(learner_email)

    other_module_id = _module_published("teacher@test.io", "Attempted other module")

    with SessionLocal() as db:
        own_module = db.get(ContentModule, own_module_id)
        other_module = db.get(ContentModule, other_module_id)
        assert own_module.published_version_id is not None
        assert other_module.published_version_id is not None
        db.add(
            AssessmentAttempt(
                learner_id=learner_uid,
                module_id=own_module_id,
                published_version_id=own_module.published_version_id,
            )
        )
        db.add(
            AssessmentAttempt(
                learner_id=uid,
                module_id=other_module_id,
                published_version_id=other_module.published_version_id,
            )
        )
        # Unrelated attempt (different learner, different owner's module):
        # must survive this erasure untouched.
        db.add(
            AssessmentAttempt(
                learner_id=learner_uid,
                module_id=other_module_id,
                published_version_id=other_module.published_version_id,
            )
        )
        db.add(
            ContentJob(
                id=f"cgj_del_{uuid.uuid4().hex[:8]}",
                teacher_id=uid,
                prompt="history",
                level="Intermediate",
                module_type="quiz",
                status="done",
                progress=100,
                stage="done",
                module_id=own_module_id,
            )
        )
        db.commit()

    res = await client.delete(f"{API}/users/me", headers=_headers(token))
    assert res.status_code == 200, res.text
    erased = res.json()["erased"]
    assert erased["assessment_attempts"] >= 2, erased
    assert erased["content_jobs"] >= 1, erased

    with SessionLocal() as db:
        assert db.get(User, uid) is None
        assert db.scalar(select(AssessmentAttempt).where(AssessmentAttempt.learner_id == uid)) is None
        assert (
            db.scalar(
                select(AssessmentAttempt).where(AssessmentAttempt.module_id == own_module_id)
            )
            is None
        )
        assert db.scalar(select(ContentJob).where(ContentJob.teacher_id == uid)) is None
        # The other teacher, their module, and the unrelated learner's
        # attempt on it are untouched.
        assert db.get(ContentModule, other_module_id) is not None
        unrelated = db.scalar(
            select(AssessmentAttempt).where(
                AssessmentAttempt.learner_id == learner_uid,
                AssessmentAttempt.module_id == other_module_id,
            )
        )
        assert unrelated is not None


def test_retention_purge_preserves_studio_job_messages():
    email = "retention-studio@test.io"
    # Create the retention subject directly to avoid an extra HTTP round-trip.
    with SessionLocal() as db:
        owner = User(
            name="retention", email=email, role="teacher", password_hash="x"
        )
        db.add(owner)
        db.flush()
        uid = owner.id
        old = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=100)
        referenced = ChatHistory(
            learner_id=uid, session_id="retention-studio", sender="user", text="keep me"
        )
        referenced.created_at = old
        unreferenced = ChatHistory(
            learner_id=uid, session_id="retention-studio", sender="user", text="purge me"
        )
        unreferenced.created_at = old
        db.add_all([referenced, unreferenced])
        db.flush()
        referenced_id = referenced.id
        unreferenced_id = unreferenced.id
        project = StudioProject(
            owner_id=uid, chat_session_id="retention-studio", title="Retention", status="draft"
        )
        db.add(project)
        db.flush()
        db.add(
            StudioJob(
                id=f"sj_ret_{uuid.uuid4().hex[:8]}",
                project_id=project.id,
                owner_id=uid,
                user_message_id=referenced_id,
                job_type="initial_generation",
                status="succeeded",
                idempotency_key=f"ret-{uuid.uuid4().hex[:8]}",
                active_key=None,
                attempt_count=1,
            )
        )
        db.commit()

    with SessionLocal() as db:
        purged = retention.purge(db, chat_days=30, agent_run_days=0)
    assert purged["chat_messages"] >= 1

    with SessionLocal() as db:
        assert db.get(ChatHistory, referenced_id) is not None
        assert db.get(ChatHistory, unreferenced_id) is None


async def test_erase_rolls_back_without_partial_deletion(client, monkeypatch):
    """An integrity failure mid-erasure must roll back everything (409)."""
    email = "erase-rollback@test.io"
    await _signup_and_login(client, email)
    with SessionLocal() as db:
        subject = db.query(User).filter(User.email == email).one()
        subject_project = StudioProject(
            owner_id=subject.id, chat_session_id="del-session-8", title="Rollback subject"
        )
        db.add(subject_project)
        db.commit()
        subject_project_id = subject_project.id
    _seed_job(email, subject_project_id, "del-session-8", status="succeeded", active_key=None)

    def _boom(*args, **kwargs):
        raise IntegrityError("INSERT INTO audit_logs", {}, Exception("forced failure"))

    monkeypatch.setattr(account_service.audit, "record", _boom)
    with SessionLocal() as db:
        subject = db.query(User).filter(User.email == email).one()
        with pytest.raises(HTTPException) as excinfo:
            account_service.erase_user(db, subject)
        assert excinfo.value.status_code == 409
        db.rollback()

    with SessionLocal() as db:
        assert db.query(User).filter(User.email == email).one_or_none() is not None
        assert db.get(StudioProject, subject_project_id) is not None
        assert (
            db.query(StudioJob).filter(StudioJob.project_id == subject_project_id).count()
            == 1
        )
        assert (
            db.query(ChatHistory)
            .filter(ChatHistory.session_id == "del-session-8")
            .count()
            >= 1
        )


@pytest.mark.skipif(
    settings.is_sqlite,
    reason="Row-lock blocking requires PostgreSQL (SQLite strips FOR UPDATE)",
)
def test_job_creation_serializes_on_project_lock(monkeypatch):
    """Creation must block on the project lock held by a deleter, then 404.

    Regression: ``create_or_get_job`` previously never locked the project
    row, so a submission racing ``delete_project`` could pass the
    active-job check and fail its foreign key at flush (HTTP 500).
    """
    monkeypatch.setattr(studio_job_service, "start_job_thread", lambda job_id: None)
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        owner = User(
            name="race",
            email=f"del-race-{suffix}@test.io",
            role="teacher",
            password_hash="x",
        )
        db.add(owner)
        db.flush()
        project = StudioProject(
            owner_id=owner.id,
            chat_session_id=f"del-race-{suffix}",
            title="Race project",
            status="draft",
        )
        db.add(project)
        db.commit()
        project_id = project.id
        owner_id = owner.id

    holder = SessionLocal()
    locked = holder.scalar(
        select(StudioProject).where(StudioProject.id == project_id).with_for_update()
    )
    assert locked is not None

    outcome: dict = {}

    def _create() -> None:
        with SessionLocal() as db:
            row = db.get(StudioProject, project_id)
            if row is None:
                # Router's get_project would 404 before job creation.
                outcome["status"] = 404
                return
            owner = db.get(User, owner_id)
            try:
                job, _created = studio_job_service.create_or_get_job(
                    db, row, owner, "race submission", f"race-{suffix}"
                )
                outcome["job_id"] = job.id
            except HTTPException as exc:
                outcome["status"] = exc.status_code
            except Exception as exc:  # noqa: BLE001
                outcome["error"] = type(exc).__name__

    thread = threading.Thread(target=_create, daemon=True)
    thread.start()
    thread.join(timeout=2.0)
    blocked = thread.is_alive()

    # Deleter wins: remove the project while creation waits on the lock.
    holder.delete(locked)
    holder.commit()
    holder.close()

    thread.join(timeout=10.0)
    assert not thread.is_alive()
    assert blocked, "job creation did not serialize on the project row lock"
    assert outcome.get("status") == 404, outcome
    assert "job_id" not in outcome

    with SessionLocal() as db:
        assert db.query(StudioJob).filter(StudioJob.project_id == project_id).count() == 0
        assert (
            db.query(ChatHistory)
            .filter(ChatHistory.session_id == f"del-race-{suffix}")
            .count()
            == 0
        )
