"""Persistent AI Studio projects backed by existing content and chat models."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.chat import ChatHistory
from app.models.content import ContentModule
from app.models.studio_job import StudioJob, StudioJobEvent
from app.models.studio_project import StudioProject
from app.models.user import User
from app.schemas.studio import (
    StudioMessageCreate,
    StudioMessageOut,
    StudioProjectCreate,
    StudioProjectUpdate,
)
from app.services import chat_service


def _project_or_404(
    db: Session, project_id: int, user: User, *, lock: bool = False
) -> StudioProject:
    stmt = select(StudioProject).where(StudioProject.id == project_id)
    if lock:
        stmt = stmt.with_for_update()
    project = db.scalar(stmt)
    if project is None or (
        project.owner_id != user.id and user.role != "admin"
    ):
        # Same response for missing and unauthorized IDs.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project not found"
        )
    return project


def _module_for_owner(
    db: Session, module_id: int, owner_id: int, *, project_id: int | None = None
) -> ContentModule:
    module = db.get(ContentModule, module_id)
    if module is None or module.created_by != owner_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid content module",
        )
    existing = db.scalar(
        select(StudioProject).where(StudioProject.content_module_id == module_id)
    )
    if existing is not None and existing.id != project_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Content module is already linked to a project",
        )
    return module


def _validate_chat_session(
    db: Session,
    session_id: str,
    owner_id: int,
    *,
    project_id: int | None = None,
) -> None:
    owners = set(
        db.scalars(
            select(ChatHistory.learner_id)
            .where(ChatHistory.session_id == session_id)
            .distinct()
        ).all()
    )
    if owners and owners != {owner_id}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid chat session association",
        )
    existing = db.scalar(
        select(StudioProject).where(StudioProject.chat_session_id == session_id)
    )
    if existing is not None and existing.id != project_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Chat session is already linked to a project",
        )


def _new_session_id(db: Session) -> str:
    for _ in range(5):
        candidate = f"studio_{uuid.uuid4().hex}"
        exists = db.scalar(
            select(StudioProject.id).where(
                StudioProject.chat_session_id == candidate
            )
        )
        if exists is None:
            return candidate
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Could not allocate a project chat session",
    )


def create_project(
    db: Session, user: User, payload: StudioProjectCreate
) -> StudioProject:
    kind = getattr(payload, "kind", "artifact") or "artifact"
    if kind == "app" and payload.content_module_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="App projects cannot link a content module",
        )
    if payload.content_module_id is not None:
        _module_for_owner(db, payload.content_module_id, user.id)
    session_id = payload.chat_session_id or _new_session_id(db)
    _validate_chat_session(db, session_id, user.id)

    project = StudioProject(
        owner_id=user.id,
        content_module_id=payload.content_module_id,
        kind=kind,
        chat_session_id=session_id,
        title=payload.title,
        status=payload.status,
    )
    db.add(project)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Project link is already in use",
        ) from exc
    db.refresh(project)
    return project


def list_projects(db: Session, user: User) -> list[StudioProject]:
    stmt = select(StudioProject).order_by(
        StudioProject.updated_at.desc(), StudioProject.id.desc()
    )
    if user.role != "admin":
        stmt = stmt.where(StudioProject.owner_id == user.id)
    return list(db.scalars(stmt).all())


def get_project(db: Session, project_id: int, user: User) -> StudioProject:
    return _project_or_404(db, project_id, user)


def update_project(
    db: Session, project_id: int, user: User, payload: StudioProjectUpdate
) -> StudioProject:
    project = _project_or_404(db, project_id, user, lock=True)
    fields = payload.model_fields_set

    if "title" in fields:
        if payload.title is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Title cannot be null",
            )
        project.title = payload.title
    if "status" in fields:
        if payload.status is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Status cannot be null",
            )
        project.status = payload.status
    if "content_module_id" in fields:
        if payload.content_module_id is None:
            project.content_module_id = None
        else:
            _module_for_owner(
                db,
                payload.content_module_id,
                project.owner_id,
                project_id=project.id,
            )
            project.content_module_id = payload.content_module_id

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Project link is already in use",
        ) from exc
    db.refresh(project)
    return project


def delete_project(db: Session, project_id: int, user: User) -> None:
    """Delete a Studio project and its owned job records, in one transaction.

    Deletion semantics:
    - The linked content module (versions, publication state) and the chat
      history are preserved and stay addressable by their existing owners.
    - Terminal Studio jobs (succeeded/failed/cancelled/awaiting
      clarification) and their replay events are deleted with the project.
      ``studio_jobs.project_id`` is a RESTRICT foreign key, so the project
      cannot be removed until its jobs are gone.
    - While any job is queued/running (``active_key`` set) deletion is
      rejected with 409 and nothing is removed.
    - Deleting an already-deleted (or unauthorized) project returns the
      same 404 as any other unauthorized access.
    """
    project = _project_or_404(db, project_id, user, lock=True)

    active_job_id = db.scalar(
        select(StudioJob.id)
        .where(
            StudioJob.project_id == project.id,
            StudioJob.active_key.isnot(None),
        )
        .limit(1)
    )
    if active_job_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a project while a Studio job is active",
        )

    job_ids = list(
        db.scalars(
            select(StudioJob.id).where(StudioJob.project_id == project.id)
        ).all()
    )
    if job_ids:
        db.execute(
            delete(StudioJobEvent).where(StudioJobEvent.job_id.in_(job_ids))
        )
        db.execute(delete(StudioJob).where(StudioJob.id.in_(job_ids)))
    # Builder projects: remove app versions explicitly. The project's own
    # current_app_version_id FK points AT a version row, so it must be nulled
    # (and flushed) before the versions can be deleted — PostgreSQL enforces
    # this, SQLite in tests does not (caught by CI, 9C-5C).
    from app.models.studio_app import StudioAppVersion

    if getattr(project, "current_app_version_id", None) is not None:
        project.current_app_version_id = None
        db.flush()
    if getattr(project, "published_app_version_id", None) is not None:
        project.published_app_version_id = None
        db.flush()
    db.execute(
        delete(StudioAppVersion).where(StudioAppVersion.project_id == project.id)
    )
    db.delete(project)
    try:
        db.commit()
    except IntegrityError as exc:
        # A job raced in between the active check and the commit; fail with
        # a controlled conflict instead of leaking a 500.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a project while a Studio job is active",
        ) from exc


def list_messages(db: Session, project_id: int, user: User):
    project = _project_or_404(db, project_id, user)
    return chat_service.get_history(
        db, project.owner_id, project.chat_session_id
    )


def add_message(
    db: Session, project_id: int, user: User, payload: StudioMessageCreate
) -> StudioMessageOut:
    project = _project_or_404(db, project_id, user)
    row = chat_service.add_message(
        db,
        project.owner_id,
        project.chat_session_id,
        "user",
        payload.text,
    )
    return StudioMessageOut(
        id=row.id,
        sender="user",
        text=row.text,
        created_at=row.created_at,
    )
