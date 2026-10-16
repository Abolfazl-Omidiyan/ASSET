"""Content module service: persist generated modules and manage publish state."""

from __future__ import annotations

import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.content import ContentModule, ModuleQuestion
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.schemas.content import ModuleOut, QuestionOut


def _serialize(module: ContentModule) -> ModuleOut:
    questions = [
        QuestionOut(
            id=q.id,
            position=q.position,
            question=q.question,
            options=json.loads(q.options) if q.options else [],
            answer=q.answer,
            explanation=q.explanation,
        )
        for q in sorted(module.questions, key=lambda q: q.position)
    ]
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
        questions=questions,
    )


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
            )
        )

    db.commit()
    db.refresh(module)
    return _serialize(module)


def list_modules(
    db: Session, *, user: User, status: str | None = None, only_mine: bool = False
) -> list[ModuleOut]:
    stmt = select(ContentModule).options(selectinload(ContentModule.questions))
    if only_mine:
        stmt = stmt.where(ContentModule.created_by == user.id)
    if status:
        stmt = stmt.where(ContentModule.status == status)
    stmt = stmt.order_by(ContentModule.created_at.desc())
    return [_serialize(m) for m in db.scalars(stmt).all()]


def get_module(db: Session, module_id: int) -> ModuleOut:
    module = db.scalar(
        select(ContentModule)
        .options(selectinload(ContentModule.questions))
        .where(ContentModule.id == module_id)
    )
    if module is None:
        raise HTTPException(status_code=404, detail="Module not found")
    return _serialize(module)


def set_status(db: Session, module_id: int, teacher: User, status: str) -> ModuleOut:
    module = db.get(ContentModule, module_id)
    if module is None:
        raise HTTPException(status_code=404, detail="Module not found")
    if module.created_by != teacher.id and teacher.role != "admin":
        raise HTTPException(status_code=403, detail="You can only modify your own modules")
    module.status = status
    db.commit()
    db.refresh(module)
    return _serialize(module)
