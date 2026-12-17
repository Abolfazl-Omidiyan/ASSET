"""Owner-authorized version history, preview and restore for AI Studio."""

from __future__ import annotations

import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion
from app.models.studio_job import StudioJob
from app.models.user import User
from app.schemas.studio import (
    StudioVersionDetailOut,
    StudioVersionOut,
    StudioVersionRestoreOut,
)
from app.services import studio_project_service, version_service


def _module_for_project(
    db: Session, project_id: int, user: User
) -> tuple[ContentModule, int]:
    project = studio_project_service.get_project(db, project_id, user)
    if project.content_module_id is None:
        raise HTTPException(status_code=404, detail="Project artifact not found")
    module = db.get(ContentModule, project.content_module_id)
    if module is None or module.created_by != project.owner_id:
        raise HTTPException(status_code=404, detail="Project artifact not found")
    return module, project.id


def _version_for_module(
    db: Session, module: ContentModule, version_id: int
) -> ContentModuleVersion:
    version = db.get(ContentModuleVersion, version_id)
    if version is None or version.module_id != module.id:
        raise HTTPException(status_code=404, detail="Version not found")
    return version


def _artifact(version: ContentModuleVersion) -> dict | None:
    if not version.artifact_json:
        return None
    try:
        value = json.loads(version.artifact_json)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def list_versions(db: Session, project_id: int, user: User) -> list[StudioVersionOut]:
    module, _ = _module_for_project(db, project_id, user)
    versions = version_service.list_versions(db, module.id)
    jobs = {
        job.result_version_id: job
        for job in db.scalars(
            select(StudioJob).where(
                StudioJob.project_id == project_id,
                StudioJob.result_version_id.isnot(None),
            )
        ).all()
    }
    out: list[StudioVersionOut] = []
    for version in versions:
        job = jobs.get(version.id)
        origin = (
            job.job_type
            if job is not None
            else "restore"
            if (version.description or "").startswith("Restored from")
            else "manual"
        )
        out.append(
            StudioVersionOut(
                id=version.id,
                version_number=version.version_number,
                description=version.description,
                created_at=version.created_at,
                is_current=version.id == module.current_version_id,
                is_published=version.id == module.published_version_id,
                origin=origin,
                job_id=job.id if job else None,
                job_status=job.status if job else None,
            )
        )
    return list(reversed(out))


def get_version(
    db: Session, project_id: int, version_id: int, user: User
) -> StudioVersionDetailOut:
    module, _ = _module_for_project(db, project_id, user)
    version = _version_for_module(db, module, version_id)
    job = db.scalar(
        select(StudioJob).where(
            StudioJob.project_id == project_id,
            StudioJob.result_version_id == version.id,
        )
    )
    return StudioVersionDetailOut(
        id=version.id,
        version_number=version.version_number,
        description=version.description,
        created_at=version.created_at,
        is_current=version.id == module.current_version_id,
        is_published=version.id == module.published_version_id,
        origin=(
            job.job_type
            if job is not None
            else "restore"
            if (version.description or "").startswith("Restored from")
            else "manual"
        ),
        job_id=job.id if job else None,
        job_status=job.status if job else None,
        module_id=module.id,
        module_type=module.module_type,
        artifact=_artifact(version),
    )


def restore_version(
    db: Session, project_id: int, version_id: int, user: User
) -> StudioVersionRestoreOut:
    module, _ = _module_for_project(db, project_id, user)
    version = _version_for_module(db, module, version_id)
    if version.id == module.current_version_id:
        raise HTTPException(
            status_code=409, detail="That version is already current"
        )
    try:
        restored = version_service.restore_version(
            db, module.id, version.version_number, created_by=user.id
        )
    except IntegrityError as exc:
        # The module/version was deleted or replaced concurrently (e.g.
        # account erasure); surface a controlled conflict, not a 500.
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Project artifact changed; reload and try again",
        ) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=404, detail="Project artifact not found"
        ) from exc
    return StudioVersionRestoreOut(
        module_id=module.id,
        previous_version_id=version.id,
        new_version_id=restored.id,
        new_version_number=restored.version_number,
        artifact=_artifact(restored),
    )
