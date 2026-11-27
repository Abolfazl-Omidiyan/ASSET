"""Content module service: persist generated modules and manage publish state."""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.content import ContentModule, ModuleQuestion
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.schemas.content import ModuleOut, QuestionOut


def _serialize(module: ContentModule, *, include_answers: bool) -> ModuleOut:
    questions = [
        QuestionOut(
            id=q.id,
            position=q.position,
            question=q.question,
            options=json.loads(q.options) if q.options else [],
            answer=q.answer if include_answers else None,
            explanation=q.explanation if include_answers else None,
            skill=q.skill,
        )
        for q in sorted(module.questions, key=lambda q: q.position)
    ]
    verification: dict[str, Any] | None = None
    if include_answers and module.verification:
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
        artifact=json.loads(module.artifact_json) if module.artifact_json else None,
    )


def _can_see_answers(user: User, module: ContentModule) -> bool:
    """Teachers/admins (and the owning teacher) see the answer key."""
    if user.role in ("teacher", "admin"):
        return True
    return False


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
    # Initial immutable version snapshot.
    try:
        from app.services import version_service
        version_service.create_version(db, module.id, module.artifact_json, description="Initial version", created_by=teacher_id)
    except Exception:
        pass
    return _serialize(module, include_answers=True)


def list_modules(
    db: Session, *, user: User, status: str | None = None, only_mine: bool = False
) -> list[ModuleOut]:
    stmt = select(ContentModule).options(selectinload(ContentModule.questions))
    if only_mine:
        stmt = stmt.where(ContentModule.created_by == user.id)
    if status:
        stmt = stmt.where(ContentModule.status == status)
    stmt = stmt.order_by(ContentModule.created_at.desc())
    include_answers = user.role in ("teacher", "admin")
    return [_serialize(m, include_answers=include_answers) for m in db.scalars(stmt).all()]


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
        # Learners can only open published modules.
        raise HTTPException(status_code=404, detail="Module not found")
    # Learners see the published snapshot, not the working draft.
    if not include_answers and module.status == "published" and module.published_version_id:
        from app.models.content_version import ContentModuleVersion
        v = db.get(ContentModuleVersion, module.published_version_id)
        if v is not None and v.module_id == module.id and v.artifact_json:
            module.artifact_json = v.artifact_json
    return _serialize(module, include_answers=include_answers)


def set_status(db: Session, module_id: int, teacher: User, new_status: str) -> ModuleOut:
    from app.services import publishing_service
    if new_status == "published":
        module = publishing_service.publish(db, module_id, teacher)
    elif new_status in ("draft", "pending"):
        module = db.get(ContentModule, module_id)
        if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
            raise HTTPException(status_code=404, detail="Module not found")
        if module.status == "published":
            module = publishing_service.unpublish(db, module_id, teacher)
        else:
            module.status = new_status
            db.commit()
            db.refresh(module)
    else:
        module = db.get(ContentModule, module_id)
        if module is None or (module.created_by != teacher.id and teacher.role != "admin"):
            raise HTTPException(status_code=404, detail="Module not found")
        module.status = new_status
        db.commit()
        db.refresh(module)
    return _serialize(module, include_answers=True)
