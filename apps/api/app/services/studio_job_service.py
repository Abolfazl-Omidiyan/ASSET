"""Durable, database-backed AI Studio generation jobs."""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal, safe_rollback
from app.models.chat import ChatHistory
from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.models.studio_job import StudioJob, StudioJobEvent
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import chat_service, studio_generation_service
from app.services.builder import service as studio_builder_service

logger = logging.getLogger("asset.studio.jobs")

QUEUED = "queued"
RUNNING = "running"
AWAITING_CLARIFICATION = "awaiting_clarification"
SUCCEEDED = "succeeded"
FAILED = "failed"
CANCELLED = "cancelled"

TERMINAL_STATES = frozenset({AWAITING_CLARIFICATION, SUCCEEDED, FAILED, CANCELLED})
ACTIVE_STATES = frozenset({QUEUED, RUNNING})

_THREADS: set[str] = set()
_THREADS_GUARD = threading.Lock()


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def _job_or_404(db: Session, job_id: str, user: User) -> StudioJob:
    job = db.get(StudioJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    project = db.get(StudioProject, job.project_id)
    if project is None or (
        project.owner_id != user.id and user.role != "admin"
    ):
        raise HTTPException(status_code=404, detail="Job not found")
    return job


def get_job(db: Session, job_id: str, user: User) -> StudioJob:
    return _job_or_404(db, job_id, user)


def get_events(db: Session, job_id: str, user: User, after: int = 0):
    job = _job_or_404(db, job_id, user)
    rows = list(
        db.scalars(
            select(StudioJobEvent)
            .where(StudioJobEvent.job_id == job_id, StudioJobEvent.seq > after)
            .order_by(StudioJobEvent.seq)
        ).all()
    )
    # Expired-cursor detection: retention may have purged older events of
    # this terminal job. If the client's cursor falls into a purged gap
    # (events exist beyond it, but the immediate successor is missing),
    # flag it instead of silently implying full delivery. Terminal jobs
    # only — active/queued/leased jobs are never purged.
    if rows:
        # Reset first: the session identity map may return instances a
        # previous call already flagged.
        rows[0].cursor_gap = bool(
            after > 0
            and job.status in TERMINAL_STATES
            and rows[0].seq > after + 1
        )
    return rows


def active_job(db: Session, project_id: int, user: User) -> StudioJob | None:
    from app.services import studio_project_service

    studio_project_service.get_project(db, project_id, user)
    return db.scalar(
        select(StudioJob)
        .where(
            StudioJob.project_id == project_id,
            StudioJob.active_key.isnot(None),
        )
        .order_by(StudioJob.created_at.desc())
        .limit(1)
    )


def append_event(
    db: Session,
    job_id: str,
    event_type: str,
    payload: dict,
    *,
    commit: bool = False,
) -> StudioJobEvent:
    current = db.scalar(
        select(func.max(StudioJobEvent.seq)).where(StudioJobEvent.job_id == job_id)
    )
    event = StudioJobEvent(
        job_id=job_id,
        seq=(current or 0) + 1,
        event_type=event_type,
        payload_json=json.dumps(payload, ensure_ascii=False),
    )
    db.add(event)
    if commit:
        db.commit()
    else:
        db.flush()
    return event


def create_or_get_job(
    db: Session,
    project: StudioProject,
    user: User,
    text: str,
    idempotency_key: str | None,
) -> tuple[StudioJob, bool]:
    """Create one durable job, or return the idempotent existing job.

    The project row is locked FOR UPDATE before any check/insert so job
    creation serializes against project deletion (which takes the same
    lock) and account erasure: either creation commits first and the
    deleter then observes the active job, or deletion commits first and
    creation observes no project (404) instead of inserting a job whose
    foreign key fails mid-flight.
    """
    locked_project = db.scalar(
        select(StudioProject)
        .where(StudioProject.id == project.id)
        .with_for_update()
    )
    if locked_project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project not found"
        )
    project = locked_project

    key = idempotency_key or uuid.uuid4().hex
    existing = db.scalar(
        select(StudioJob).where(
            StudioJob.project_id == project.id,
            StudioJob.idempotency_key == key,
        )
    )
    if existing is not None:
        start_job_thread(existing.id)
        return existing, False

    active = db.scalar(
        select(StudioJob).where(StudioJob.active_key == project.id)
    )
    if active is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A Studio job is already active for this project",
        )

    base_module_id = project.content_module_id
    base_version_id = None
    job_type = "initial_generation"
    if getattr(project, "kind", "artifact") == "app":
        # Builder pipeline (Phase 9C): no content module is involved; the
        # current app version (if any) is the edit base.
        if project.current_app_version_id is None:
            job_type = "app_create"
        else:
            job_type = "app_edit"
            base_version_id = project.current_app_version_id
        base_module_id = None
    elif base_module_id is not None:
        module = db.get(ContentModule, base_module_id)
        if module is None or module.created_by != project.owner_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The project artifact is no longer available",
            )
        if module.current_version_id is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The project artifact has no current version",
            )
        job_type = "revision"
        base_version_id = module.current_version_id

    message = chat_service.add_message(
        db,
        project.owner_id,
        project.chat_session_id,
        "user",
        text,
        commit=False,
    )
    job = StudioJob(
        id=f"sj_{uuid.uuid4().hex[:20]}",
        project_id=project.id,
        owner_id=project.owner_id,
        user_message_id=message.id,
        job_type=job_type,
        status=QUEUED,
        idempotency_key=key,
        active_key=project.id,
        base_module_id=base_module_id,
        base_version_id=base_version_id,
        attempt_count=0,
    )
    db.add(job)
    db.flush()
    append_event(
        db,
        job.id,
        "status",
        {
            "stage": "accepted",
            "user_message_id": message.id,
            "text": "Request accepted and queued.",
        },
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(StudioJob).where(
                StudioJob.project_id == project.id,
                StudioJob.idempotency_key == key,
            )
        )
        if existing is not None:
            start_job_thread(existing.id)
            return existing, False
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A Studio job is already active for this project",
        )
    db.refresh(job)
    start_job_thread(job.id)
    return job, True


def cancel_job(db: Session, job_id: str, user: User) -> StudioJob:
    """Cancel a job that has not started yet (Phase 9C-3 cancellation design).

    Only QUEUED jobs can be cancelled: the transition is a compare-and-swap
    on status so a racing claim either wins first (cancel then 409s) or the
    cancel wins and the claim can never take the job. Running jobs are not
    cancellable in this phase — executor termination for running builds is
    9C-3b work; terminal jobs are immutable (409).
    """
    job = _job_or_404(db, job_id, user)
    if job.status != QUEUED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a queued job can be cancelled in this phase",
        )
    now = _utcnow()
    result = db.execute(
        update(StudioJob)
        .where(StudioJob.id == job_id, StudioJob.status == QUEUED)
        .values(
            status=CANCELLED,
            active_key=None,
            completed_at=now,
            lease_owner=None,
            lease_expires_at=None,
            updated_at=now,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a queued job can be cancelled in this phase",
        )
    append_event(db, job_id, "status", {"stage": "cancelled", "text": "Job cancelled before it started."})
    append_event(db, job_id, "done", {})
    db.commit()
    db.refresh(job)
    return job


def _claim_job(db: Session, job_id: str, worker_id: str) -> StudioJob | None:
    now = _utcnow()
    lease_until = now + timedelta(seconds=settings.studio_job_lease_seconds)
    result = db.execute(
        update(StudioJob)
        .where(
            StudioJob.id == job_id,
            or_(
                StudioJob.status == QUEUED,
                and_(
                    StudioJob.status == RUNNING,
                    or_(
                        StudioJob.lease_expires_at.is_(None),
                        StudioJob.lease_expires_at < now,
                    ),
                ),
            ),
        )
        .values(
            status=RUNNING,
            lease_owner=worker_id,
            lease_expires_at=lease_until,
            attempt_count=StudioJob.attempt_count + 1,
            started_at=func.coalesce(StudioJob.started_at, now),
            updated_at=now,
        )
    )
    db.commit()
    if result.rowcount != 1:
        return None
    job = db.get(StudioJob, job_id)
    if job is not None:
        append_event(
            db,
            job.id,
            "status",
            {"stage": "running", "text": "The Studio agent is working."},
            commit=True,
        )
        db.refresh(job)
    return job


def _renew_lease(db: Session, job_id: str, worker_id: str) -> bool:
    """Renew only when this worker still owns a running job."""
    now = _utcnow()
    result = db.execute(
        update(StudioJob)
        .where(
            StudioJob.id == job_id,
            StudioJob.lease_owner == worker_id,
            StudioJob.status == RUNNING,
        )
        .values(
            lease_expires_at=now
            + timedelta(seconds=settings.studio_job_lease_seconds),
            updated_at=now,
        )
    )
    db.commit()
    return result.rowcount == 1


class _LeaseHeartbeat:
    def __init__(self, job_id: str, worker_id: str):
        self.job_id = job_id
        self.worker_id = worker_id
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        interval = max(5, settings.studio_job_heartbeat_seconds)
        while not self._stop.wait(interval):
            with SessionLocal() as db:
                _renew_lease(db, self.job_id, self.worker_id)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *args):
        self._stop.set()
        self._thread.join(timeout=5)


def _assistant_message_exists(db: Session, project: StudioProject, since: datetime) -> bool:
    return (
        db.scalar(
            select(ChatHistory.id)
            .where(
                ChatHistory.learner_id == project.owner_id,
                ChatHistory.session_id == project.chat_session_id,
                ChatHistory.sender == "agent",
                ChatHistory.kind.like("studio%"),
                ChatHistory.created_at >= since,
            )
            .limit(1)
        )
        is not None
    )


def _reconcile_before_execution(db: Session, job: StudioJob) -> bool:
    """Return True when existing committed work already completes the job."""
    project = db.get(StudioProject, job.project_id)
    if project is None:
        return False

    if job.job_type == "initial_generation" and project.content_module_id:
        module = db.get(ContentModule, project.content_module_id)
        if module is not None and module.current_version_id:
            job.status = SUCCEEDED
            job.active_key = None
            job.result_module_id = module.id
            job.result_version_id = module.current_version_id
            job.completed_at = _utcnow()
            append_event(
                db,
                job.id,
                "artifact",
                {"module_id": module.id, "artifact_kind": module.module_type},
            )
            append_event(
                db,
                job.id,
                "version",
                {"module_id": module.id, "version_id": module.current_version_id},
            )
            append_event(
                db,
                job.id,
                "preview_ready",
                {"module_id": module.id, "version_id": module.current_version_id},
            )
            if not _assistant_message_exists(db, project, job.created_at):
                chat_service.add_message(
                    db,
                    project.owner_id,
                    project.chat_session_id,
                    "agent",
                    "Recovered a completed generation. The artifact is available in the preview.",
                    kind="studio_artifact",
                    commit=False,
                )
            append_event(db, job.id, "done", {})
            db.commit()
            return True

    if job.job_type == "revision" and job.base_version_id and job.base_module_id:
        module = db.get(ContentModule, job.base_module_id)
        if module is not None and module.current_version_id != job.base_version_id:
            versions = db.scalars(
                select(ContentModuleVersion)
                .where(
                    ContentModuleVersion.module_id == module.id,
                    ContentModuleVersion.description.like(f"studio:{job.id}:%"),
                )
                .order_by(ContentModuleVersion.version_number.desc())
            ).all()
            if versions:
                version = versions[0]
                job.status = SUCCEEDED
                job.active_key = None
                job.result_module_id = module.id
                job.result_version_id = version.id
                job.completed_at = _utcnow()
                append_event(
                    db,
                    job.id,
                    "version",
                    {"module_id": module.id, "version_id": version.id},
                )
                append_event(
                    db,
                    job.id,
                    "preview_ready",
                    {"module_id": module.id, "version_id": version.id},
                )
                append_event(db, job.id, "done", {})
                db.commit()
                return True

    if job.job_type in ("app_create", "app_edit"):
        # Builder crash recovery: the version was persisted (idempotency key
        # in its description) but the job never finished — never rebuild.
        from app.models.studio_app import StudioAppVersion

        built = db.scalars(
            select(StudioAppVersion)
            .where(
                StudioAppVersion.project_id == job.project_id,
                StudioAppVersion.description.like(f"builder:{job.id}:%"),
            )
            .order_by(StudioAppVersion.version_number.desc())
        ).all()
        if built:
            version = built[0]
            job.status = SUCCEEDED
            job.active_key = None
            job.result_module_id = None
            job.result_version_id = version.id
            job.completed_at = _utcnow()
            append_event(
                db,
                job.id,
                "preview_ready",
                {"version_id": version.id, "version_number": version.version_number},
            )
            append_event(db, job.id, "done", {})
            db.commit()
            return True
    return False


def _finish_job(
    db: Session,
    job_id: str,
    worker_id: str,
    *,
    status_value: str,
    events: list[tuple[str, dict]],
    result_module_id: int | None = None,
    result_version_id: int | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    job = db.get(StudioJob, job_id)
    if job is None or job.lease_owner != worker_id or job.status != RUNNING:
        return
    for event_type, payload in events:
        append_event(db, job_id, event_type, payload)
    job.status = status_value
    job.active_key = None
    job.error_code = error_code
    job.error_message = error_message
    job.result_module_id = result_module_id
    job.result_version_id = result_version_id
    job.completed_at = _utcnow()
    job.lease_owner = None
    job.lease_expires_at = None
    append_event(db, job_id, "done", {})
    db.commit()


def _execute_job(job_id: str, worker_id: str) -> None:
    with _LeaseHeartbeat(job_id, worker_id), SessionLocal() as db:
        try:
            job = db.get(StudioJob, job_id)
            if job is None or job.lease_owner != worker_id:
                return
            if _reconcile_before_execution(db, job):
                return

            project = db.get(StudioProject, job.project_id)
            owner = db.get(User, job.owner_id) if project else None
            message = db.get(ChatHistory, job.user_message_id)
            if (
                project is None
                or owner is None
                or message is None
                or message.learner_id != project.owner_id
                or message.session_id != project.chat_session_id
            ):
                _finish_job(
                    db,
                    job_id,
                    worker_id,
                    status_value=FAILED,
                    events=[
                        (
                            "error",
                            {
                                "detail": "The Studio request could not be recovered.",
                                "code": "invalid_job_context",
                            },
                        )
                    ],
                    error_code="invalid_job_context",
                    error_message="Project, owner or message ownership mismatch",
                )
                return

            if (
                job.job_type == "revision"
                and job.base_version_id is not None
                and project.content_module_id is not None
            ):
                module = db.get(ContentModule, project.content_module_id)
                if (
                    module is None
                    or module.current_version_id != job.base_version_id
                ):
                    _finish_job(
                        db,
                        job_id,
                        worker_id,
                        status_value=FAILED,
                        events=[
                            (
                                "error",
                                {
                                    "detail": "This revision is stale. Reload the latest artifact and try again.",
                                    "code": "stale_revision",
                                },
                            )
                        ],
                        error_code="stale_revision",
                        error_message="Base version is no longer current",
                    )
                    return

            if job.job_type in ("app_create", "app_edit"):
                # Builder pipeline (Phase 9C): same durable job/SSE lifecycle,
                # different executor. Success events are emitted only after
                # the builder service has persisted the new version.
                if (
                    job.job_type == "app_edit"
                    and job.base_version_id is not None
                    and project.current_app_version_id != job.base_version_id
                ):
                    _finish_job(
                        db,
                        job_id,
                        worker_id,
                        status_value=FAILED,
                        events=[
                            (
                                "error",
                                {
                                    "detail": "This edit is stale. Reload the latest application and try again.",
                                    "code": "stale_revision",
                                },
                            )
                        ],
                        error_code="stale_revision",
                        error_message="Base app version is no longer current",
                    )
                    return

                outcome = studio_builder_service.execute_app_job(
                    db, job, project, owner, message.text
                )
                app_events: list[tuple[str, dict]] = []
                if outcome.plan:
                    app_events.append(("plan", outcome.plan))
                if outcome.files:
                    app_events.append(("files", {"files": outcome.files}))
                if outcome.build:
                    app_events.append(("build", outcome.build))
                if outcome.kind == "artifact":
                    app_events.append(
                        (
                            "preview_ready",
                            {
                                "version_id": outcome.version_id,
                                "version_number": outcome.version_number,
                                "preview_ref": outcome.preview_ref,
                                "artifact_key": outcome.artifact_key,
                            },
                        )
                    )
                    app_events.append(
                        ("delta", {"message_id": outcome.message_id, "text": outcome.text})
                    )
                    _finish_job(
                        db,
                        job_id,
                        worker_id,
                        status_value=SUCCEEDED,
                        events=app_events,
                        result_module_id=None,
                        result_version_id=outcome.version_id,
                    )
                else:
                    app_events.append(
                        (
                            "error",
                            {
                                "message_id": outcome.message_id,
                                "detail": outcome.text,
                                "code": outcome.error_code,
                            },
                        )
                    )
                    _finish_job(
                        db,
                        job_id,
                        worker_id,
                        status_value=FAILED,
                        events=app_events,
                        result_module_id=None,
                        result_version_id=None,
                        error_code=outcome.error_code,
                        error_message=outcome.text,
                    )
                return

            result = studio_generation_service.process_message(
                db,
                project,
                owner,
                message.text,
                correlation_id=job_id,
            )
            project = db.get(StudioProject, job.project_id)
            module_id = result.module_id or (
                project.content_module_id if project else None
            )
            version_id = result.version_id
            if version_id is None and module_id and result.kind != "unchanged":
                module = db.get(ContentModule, module_id)
                version_id = module.current_version_id if module else None

            events: list[tuple[str, dict]] = []
            if result.plan:
                events.append(("plan", result.plan))
            # Non-negotiable: success events only after the artifact (and its
            # version) are actually persisted and linked. A generation result
            # without a module/version is a persistence failure, not success.
            persistence_failed = result.kind in ("artifact", "revision") and (
                module_id is None or version_id is None
            )
            finish_error_code = result.error_code
            finish_error_message = result.text if result.kind == "error" else None
            if persistence_failed:
                events.append(
                    (
                        "error",
                        {
                            "message_id": result.message_id,
                            "detail": "The generated artifact could not be saved completely. Please retry.",
                            "code": "artifact_persistence_failed",
                        },
                    )
                )
                status_value = FAILED
                finish_error_code = "artifact_persistence_failed"
                finish_error_message = "Artifact or version was not persisted"
            elif result.kind == "clarification":
                events.append(
                    (
                        "clarification",
                        {
                            "message_id": result.message_id,
                            "text": result.text,
                            "questions": result.questions,
                        },
                    )
                )
                status_value = AWAITING_CLARIFICATION
            elif result.kind in ("artifact", "revision"):
                events.extend(
                    [
                        (
                            "artifact",
                            {
                                "message_id": result.message_id,
                                "module_id": module_id,
                                "artifact_kind": result.artifact_kind,
                            },
                        ),
                        (
                            "version",
                            {
                                "message_id": result.message_id,
                                "module_id": module_id,
                                "version_id": version_id,
                                "version_number": result.version_number,
                            },
                        ),
                        (
                            "preview_ready",
                            {"module_id": module_id, "version_id": version_id},
                        ),
                        (
                            "delta",
                            {"message_id": result.message_id, "text": result.text},
                        ),
                    ]
                )
                status_value = SUCCEEDED
            elif result.kind == "unchanged":
                # Requirements already applied: a durable confirmation, never a
                # clarification loop and never a duplicate version.
                events.append(
                    (
                        "delta",
                        {"message_id": result.message_id, "text": result.text},
                    )
                )
                status_value = SUCCEEDED
            else:
                events.append(
                    (
                        "error",
                        {
                            "message_id": result.message_id,
                            "detail": result.text,
                            "code": result.error_code,
                        },
                    )
                )
                status_value = FAILED

            _finish_job(
                db,
                job_id,
                worker_id,
                status_value=status_value,
                events=events,
                result_module_id=module_id,
                result_version_id=version_id,
                error_code=finish_error_code,
                error_message=finish_error_message if status_value == FAILED else None,
            )
        except Exception as exc:
            safe_rollback(db)
            logger.exception("Studio job execution failed", extra={"job_id": job_id})
            # Classify with the same taxonomy as process_message so durable
            # error events keep the meaningful category instead of collapsing
            # every infra failure into job_failed.
            job_error_code, job_error_message = (
                studio_generation_service._classify_generation_error(exc)
            )
            try:
                job_row = db.get(StudioJob, job_id)
                if job_row is None:
                    return
                project = db.get(StudioProject, job_row.project_id)
                module_id = project.content_module_id if project else None
                version_id = None
                if module_id:
                    module = db.get(ContentModule, module_id)
                    version_id = module.current_version_id if module else None
                _finish_job(
                    db,
                    job_id,
                    worker_id,
                    status_value=FAILED,
                    events=[
                        (
                            "error",
                            {
                                "detail": f"{job_error_message} The last valid preview is unchanged.",
                                "code": job_error_code,
                            },
                        )
                    ],
                    result_module_id=module_id,
                    result_version_id=version_id,
                    error_code=job_error_code,
                    error_message=job_error_message,
                )
            except Exception:
                safe_rollback(db)
                logger.exception(
                    "Studio job failure reconciliation failed",
                    extra={"job_id": job_id},
                )


def _run_job_thread(job_id: str) -> None:
    worker_id = _worker_id()
    try:
        with SessionLocal() as db:
            job = _claim_job(db, job_id, worker_id)
        if job is not None:
            _execute_job(job_id, worker_id)
    except Exception:
        logger.exception("Studio worker thread crashed", extra={"job_id": job_id})
        try:
            with SessionLocal() as db:
                job = db.get(StudioJob, job_id)
                if job is not None and (
                    job.status == QUEUED
                    or (
                        job.status == RUNNING
                        and job.lease_owner == worker_id
                    )
                ):
                    job.status = FAILED
                    job.active_key = None
                    job.error_code = "worker_crashed"
                    job.error_message = "The Studio worker stopped unexpectedly."
                    job.completed_at = _utcnow()
                    job.lease_owner = None
                    job.lease_expires_at = None
                    append_event(
                        db,
                        job_id,
                        "error",
                        {
                            "detail": "The Studio worker stopped unexpectedly. Retry the request.",
                            "code": "worker_crashed",
                        },
                    )
                    append_event(db, job_id, "done", {})
                    db.commit()
        except Exception:
            logger.exception(
                "Studio worker crash reconciliation failed",
                extra={"job_id": job_id},
            )
    finally:
        with _THREADS_GUARD:
            _THREADS.discard(job_id)


def start_job_thread(job_id: str) -> None:
    with _THREADS_GUARD:
        if job_id in _THREADS:
            return
        _THREADS.add(job_id)
    thread = threading.Thread(
        target=_run_job_thread,
        args=(job_id,),
        name=f"studio-job-{job_id}",
        daemon=True,
    )
    thread.start()


def recover_jobs(limit: int = 50) -> None:
    """Start workers for queued or lease-expired jobs after a restart."""
    now = _utcnow()
    with SessionLocal() as db:
        jobs = db.scalars(
            select(StudioJob)
            .where(
                or_(
                    StudioJob.status == QUEUED,
                    and_(
                        StudioJob.status == RUNNING,
                        or_(
                            StudioJob.lease_expires_at.is_(None),
                            StudioJob.lease_expires_at < now,
                        ),
                    ),
                )
            )
            .order_by(StudioJob.created_at)
            .limit(limit)
        ).all()
        job_ids = [job.id for job in jobs]
    for job_id in job_ids:
        start_job_thread(job_id)


def iter_job_events(job_id: str, after: int = 0, timeout_seconds: int | None = None):
    """Yield (seq, event_type, payload) until terminal state or timeout."""
    # Self-heal a job whose in-process worker died or was never started.
    # Database claiming still prevents duplicate execution across workers.
    start_job_thread(job_id)
    timeout = (
        settings.studio_job_stream_timeout_seconds
        if timeout_seconds is None
        else timeout_seconds
    )
    deadline = time.monotonic() + timeout
    cursor = after
    first_batch = True
    while True:
        with SessionLocal() as db:
            # Read the job status FIRST: status and its terminal events are
            # committed atomically, and each statement gets a fresh snapshot
            # (SQLite autocommit reads, PostgreSQL READ COMMITTED). Reading
            # events first could observe a terminal status whose final
            # error/done batch was not yet visible, truncating the stream.
            job = db.get(StudioJob, job_id)
            status_value = job.status if job else FAILED
            events = db.scalars(
                select(StudioJobEvent)
                .where(StudioJobEvent.job_id == job_id, StudioJobEvent.seq > cursor)
                .order_by(StudioJobEvent.seq)
            ).all()
            payloads = []
            for index, event in enumerate(events):
                payload = json.loads(event.payload_json)
                # Expired-cursor gap on the first streamed batch (retention
                # purged events after the client's cursor): flag it on the
                # first event so the client never mistakes this replay for
                # complete delivery. Terminal jobs only (never purged
                # while active); cursor advanced per event afterwards.
                if (
                    first_batch
                    and index == 0
                    and after > 0
                    and status_value in TERMINAL_STATES
                    and event.seq > after + 1
                ):
                    payload = {**payload, "cursor_gap": True}
                payloads.append((event.seq, event.event_type, payload))
            first_batch = False
        for payload in payloads:
            cursor = payload[0]
            yield payload
        if status_value in TERMINAL_STATES:
            return
        if time.monotonic() >= deadline:
            return
        time.sleep(0.5)
