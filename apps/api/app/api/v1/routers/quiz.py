"""Server-side quiz grading endpoints.

The client only ever holds question IDs + options. Chat practice receives
post-answer feedback for the learner's own session question; module practice
receives correctness and mastery updates but never the stored answer key or
explanation.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_role
from app.models.user import User
from app.schemas.quiz import GradeRequest, GradeResult, ModuleGradeRequest
from app.services import quiz_service

router = APIRouter(prefix="/quiz", tags=["quiz"])


@router.post("/practice/{question_id}/answer", response_model=GradeResult)
def answer_practice(
    question_id: int,
    payload: GradeRequest,
    learner: User = Depends(require_role("learner", "teacher", "admin")),
    db: Session = Depends(get_db),
) -> GradeResult:
    """Grade an answer to an on-the-fly chat quiz question."""
    return quiz_service.grade_practice(
        db, learner, question_id=question_id, selected=payload.selected
    )


@router.post("/modules/{question_id}/answer", response_model=GradeResult)
def answer_module(
    question_id: int,
    payload: ModuleGradeRequest,
    learner: User = Depends(require_role("learner", "teacher", "admin")),
    db: Session = Depends(get_db),
) -> GradeResult:
    """Grade an answer against the displayed published module version."""
    return quiz_service.grade_module(
        db,
        learner,
        question_id=question_id,
        selected=payload.selected,
        published_version_id=payload.published_version_id,
    )
