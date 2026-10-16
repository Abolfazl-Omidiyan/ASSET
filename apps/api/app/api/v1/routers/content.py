"""Teacher content generation & publishing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.agents import orchestrator
from app.core.deps import get_current_user, get_db, require_role
from app.models.user import User
from app.schemas.content import GenerateContentRequest, ModuleOut, PublishRequest
from app.services import content_service

router = APIRouter(prefix="/content", tags=["content"])


@router.post("/generate", response_model=ModuleOut, status_code=status.HTTP_201_CREATED)
def generate_content(
    payload: GenerateContentRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> ModuleOut:
    agent_payload, confidence = orchestrator.generate_module_content(
        prompt=payload.prompt, level=payload.level, module_type=payload.module_type
    )
    return content_service.create_module(
        db,
        teacher_id=teacher.id,
        prompt=payload.prompt,
        module_type=payload.module_type,
        level=payload.level,
        payload=agent_payload,
        confidence=confidence,
        status="pending",
    )


@router.get("", response_model=list[ModuleOut])
def list_content(
    status_filter: str | None = None,
    mine: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ModuleOut]:
    # Learners only ever see published modules; teachers see everything.
    effective_status = status_filter
    only_mine = mine and current_user.role in ("teacher", "admin")
    if current_user.role == "learner":
        effective_status = "published"
    return content_service.list_modules(
        db, user=current_user, status=effective_status, only_mine=only_mine
    )


@router.get("/{module_id}", response_model=ModuleOut)
def get_content(
    module_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModuleOut:
    return content_service.get_module(db, module_id)


@router.post("/{module_id}/status", response_model=ModuleOut)
def set_status(
    module_id: int,
    payload: PublishRequest,
    teacher: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> ModuleOut:
    return content_service.set_status(db, module_id, teacher, payload.status)
