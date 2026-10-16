"""Progress & analytics endpoints.

Note: for chat-generated quizzes the client still has the answer key (Phase 4
moves grading fully server-side for persisted modules). This endpoint records
the outcome so analytics and mastery are real rather than mocked.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.progress import AttemptOut, MasteryOut, ProgressOut, RecordAttemptRequest
from app.services import progress_service

router = APIRouter(prefix="/progress", tags=["progress"])


@router.get("/me", response_model=ProgressOut)
def my_progress(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> ProgressOut:
    return progress_service.get_progress(db, current_user.id)


@router.get("/attempts", response_model=list[AttemptOut])
def my_attempts(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AttemptOut]:
    return progress_service.list_attempts(db, current_user.id, limit=limit)


@router.post("/attempts", response_model=AttemptOut)
def record_attempt(
    payload: RecordAttemptRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttemptOut:
    attempt = progress_service.record_attempt(
        db,
        learner_id=current_user.id,
        is_correct=payload.is_correct,
        skill=payload.skill,
        given_answer=payload.given_answer,
        session_id=payload.session_id,
        module_id=payload.module_id,
        module_question_id=payload.module_question_id,
    )
    return AttemptOut.model_validate(attempt)


@router.get("/skills", response_model=list[MasteryOut])
def my_skills(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[MasteryOut]:
    return progress_service.get_progress(db, current_user.id).skills
