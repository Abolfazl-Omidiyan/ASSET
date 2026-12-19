"""Content module service: persist generated modules and manage publish state."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.content import ContentModule, ModuleQuestion
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.schemas.content import ModuleOut, QuestionOut
from app.schemas.publication import PublishedModuleSnapshot
from app.services import publication_snapshot
from app.services.artifact_projection import learner_safe_artifact

logger = logging.getLogger("asset.content")


def _load_artifact(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        artifact = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return artifact if isinstance(artifact, dict) else None


@dataclass(frozen=True)
class PublishedContent:
    """One published version: snapshot, artifact and identity together."""

    version_id: int
    snapshot: PublishedModuleSnapshot
    artifact: dict[str, Any] | None


def _published_content(
    db: Session, module: ContentModule
) -> PublishedContent | None:
    """Resolve a complete publication, never a working draft."""
    if module.status != "published" or not module.published_version_id:
        return None
    from app.models.content_version import ContentModuleVersion

    version = db.get(ContentModuleVersion, module.published_version_id)
    if version is None or version.module_id != module.id:
        return None
    snapshot = publication_snapshot.load_snapshot(version)
    if snapshot is None:
        return None
    try:
        artifact = publication_snapshot.load_version_artifact(version)
        publication_snapshot.validate_artifact_for_module(
            snapshot.module_type, artifact
        )
    except ValueError:
        return None
    return PublishedContent(
        version_id=version.id, snapshot=snapshot, artifact=artifact
    )


def _published_content_by_token(db: Session, token: str) -> PublishedContent | None:
    module = db.query(ContentModule).filter(ContentModule.share_token == token).first()
    if module is None:
        return None
    return _published_content(db, module)


def _serialize(
    module: ContentModule,
    *,
    include_answers: bool,
    published: PublishedContent | None = None,
) -> ModuleOut:
    if include_answers:
        questions = [
            QuestionOut(
                id=q.id,
                position=q.position,
                question=q.question,
                options=json.loads(q.options) if q.options else [],
                answer=q.answer,
                explanation=q.explanation,
                skill=q.skill,
            )
            for q in sorted(module.questions, key=lambda q: q.position)
        ]
        verification: dict[str, Any] | None = None
        if module.verification:
            try:
                verification = json.loads(module.verification)
            except (TypeError, ValueError):
                verification = None
        return ModuleOut(
            id=module.id,
            title=module.title,
            module_type=module.module_type,
            level=module.level,
            topic=module.topic,
            body=module.body,
            summary=module.summary,
            confidence=module.confidence,
            status=module.status,
            created_by=module.created_by,
            created_at=module.created_at,
            verification=verification,
            questions=questions,
            artifact=_load_artifact(module.artifact_json),
            published_version_id=module.published_version_id,
            current_version_id=module.current_version_id,
        )

    if published is None:
        raise HTTPException(status_code=404, detail="Module not found")
    snapshot = published.snapshot
    artifact = published.artifact
    return ModuleOut(
        id=module.id,
        title=snapshot.title,
        module_type=snapshot.module_type,
        level=snapshot.level,
        topic=snapshot.topic,
        body=snapshot.body,
        summary=snapshot.summary,
        confidence=snapshot.confidence,
        status=module.status,
        created_by=snapshot.created_by,
        created_at=snapshot.created_at,
        verification=None,
        questions=[
            QuestionOut(
                id=question.id,
                position=question.position,
                question=question.question,
                options=question.options,
                answer=None,
                explanation=None,
                skill=question.skill,
            )
            for question in snapshot.questions
        ],
        artifact=(
            learner_safe_artifact(artifact, snapshot.module_type)
            if artifact is not None
            else None
        ),
        published_version_id=published.version_id,
    )


def _can_see_answers(user: User, module: ContentModule) -> bool:
    """Only admins and the teacher who owns the module see the answer key."""
    if user.role == "admin":
        return True
    return user.role == "teacher" and module.created_by == user.id


def create_module(
    db: Session,
    *,
    teacher_id: int,
    prompt: str,
    module_type: str,
    level: str,
    payload: AgentPayload,
    confidence: float = 0.0,
    status: str = "pending",
    verification: dict[str, Any] | None = None,
    artifact: dict[str, Any] | None = None,
) -> ModuleOut:
    module = ContentModule(
        title=payload.title or prompt[:60],
        module_type=module_type,
        level=level,
        topic=payload.description[:150] if payload.description else None,
        body=payload.text_response,
        summary=payload.description,
        source_prompt=prompt,
        confidence=confidence,
        status=status,
        verification=json.dumps(verification) if verification else None,
        artifact_json=json.dumps(artifact) if artifact else None,
        created_by=teacher_id,
    )
    db.add(module)
    db.flush()

    for idx, q in enumerate(payload.questions):
        db.add(
            ModuleQuestion(
                module_id=module.id,
                position=idx,
                question=q.question,
                options=json.dumps(q.options),
                answer=q.answer,
                explanation=q.explanation,
                skill=q.skill,
            )
        )

    db.commit()
    db.refresh(module)
    # Initial immutable version snapshot. A failure here leaves the module
    # without a current version; callers that link projects to the result
    # (AI Studio) must check ``current_version_id`` and refuse the link.
    # Never swallow this silently: the traceback is the only evidence.
    try:
        from app.services import version_service
        version_service.create_version(db, module.id, module.artifact_json, description="Initial version", created_by=teacher_id)
    except Exception:
        logger.exception(
            "Initial version creation failed for module",
            extra={"module_id": module.id},
        )
    return _serialize(module, include_answers=True)


def list_modules(
    db: Session, *, user: User, status: str | None = None, only_mine: bool = False
) -> list[ModuleOut]:
    stmt = select(ContentModule).options(selectinload(ContentModule.questions))
    if only_mine:
        stmt = stmt.where(ContentModule.created_by == user.id)
    elif user.role == "teacher":
        # A teacher sees their own drafts plus other teachers' published work.
        stmt = stmt.where(
            or_(
                ContentModule.created_by == user.id,
                ContentModule.status == "published",
            )
        )
    elif user.role != "admin":
        # Learners only ever see published content.
        stmt = stmt.where(ContentModule.status == "published")
    if status:
        stmt = stmt.where(ContentModule.status == status)
    stmt = stmt.order_by(ContentModule.created_at.desc())

    out: list[ModuleOut] = []
    for module in db.scalars(stmt).all():
        include_answers = _can_see_answers(user, module)
        if include_answers:
            out.append(_serialize(module, include_answers=True))
            continue
        published = _published_content(db, module)
        if published is None:
            # A broken publication is unavailable, never the working draft.
            continue
        out.append(_serialize(module, include_answers=False, published=published))
    return out


def get_module(db: Session, module_id: int, *, user: User) -> ModuleOut:
    module = db.scalar(
        select(ContentModule)
        .options(selectinload(ContentModule.questions))
        .where(ContentModule.id == module_id)
    )
    if module is None:
        raise HTTPException(status_code=404, detail="Module not found")

    include_answers = _can_see_answers(user, module)
    if not include_answers and module.status != "published":
        # Neither learners nor other teachers can open a private draft.
        raise HTTPException(status_code=404, detail="Module not found")

    # Non-owners see the frozen published snapshot, never the working draft.
    if include_answers:
        return _serialize(module, include_answers=True)
    published = _published_content(db, module)
    if published is None:
        raise HTTPException(status_code=404, detail="Module not found")
    return _serialize(module, include_answers=False, published=published)


def set_status(db: Session, module_id: int, teacher: User, new_status: str) -> ModuleOut:
    module = db.get(ContentModule, module_id)
    if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
        raise HTTPException(status_code=404, detail="Module not found")

    from app.services import publishing_service

    try:
        if new_status == "published":
            module = publishing_service.publish(db, module_id, teacher)
        elif new_status in ("draft", "pending"):
            if module.status == "published":
                module = publishing_service.unpublish(db, module_id, teacher)
            else:
                module.status = new_status
                db.commit()
                db.refresh(module)
        else:
            module.status = new_status
            db.commit()
            db.refresh(module)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _serialize(module, include_answers=True)
