"""Feedback capture (8D): explicit learner signals from the chat UI."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_role
from app.models.user import User
from app.schemas.iteration import FeedbackCreate
from app.services import feedback_service

router = APIRouter(prefix="/feedback", tags=["feedback"])


@router.post("")
def submit_feedback(
    payload: FeedbackCreate,
    learner: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Record a 👍 / 👎 / explain-again event for the improvement loop (8D)."""
    event = feedback_service.record(
        db,
        learner,
        kind=payload.kind,
        skill=payload.skill,
        context=payload.context,
    )
    return {
        "id": event.id,
        "kind": event.kind,
        "skill": event.skill,
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


@router.get("/summary")
def feedback_summary(
    _user: User = Depends(require_role("teacher", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Roll-up for teachers: counts by kind/skill over the last two weeks."""
    return feedback_service.summary(db)
