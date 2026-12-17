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
from app.schemas.progress import (
    AnalysisOut,
    AttemptOut,
    MemoryOut,
    ProgressOut,
)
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


@router.get("/analysis", response_model=AnalysisOut)
def my_analysis(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> AnalysisOut:
    """The agent's review: what the learner failed at and what to drill next."""
    return progress_service.build_analysis(db, current_user.id)


@router.get("/memory", response_model=MemoryOut)
def my_memory(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> MemoryOut:
    """The tutor's long-term pedagogical memory about this learner."""
    memory = progress_service.get_memory(db, current_user.id)
    if memory is None:
        return MemoryOut()
    return MemoryOut.model_validate(memory)
