"""Server-side quiz grading endpoints.

The client only ever holds question IDs + options; it posts the selected option
here and receives correctness, the correct answer, the explanation and the
updated mastery/level.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_role
from app.models.user import User
from app.schemas.quiz import GradeRequest, GradeResult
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
    payload: GradeRequest,
    learner: User = Depends(require_role("learner", "teacher", "admin")),
    db: Session = Depends(get_db),
) -> GradeResult:
    """Grade an answer to a question from a published module."""
    return quiz_service.grade_module(
        db, learner, question_id=question_id, selected=payload.selected
    )
