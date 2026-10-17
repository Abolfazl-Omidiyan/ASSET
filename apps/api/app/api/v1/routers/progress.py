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
    MasteryOut,
    MemoryOut,
    ProgressOut,
    RecordAttemptRequest,
)
from app.services import observability, progress_service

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


@router.get("/agent-runs")
def my_agent_runs(
    limit: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Agent-step observability + today's quota usage, for the current user."""
    runs = observability.recent_runs(db, current_user.id, limit=limit)
    return {
        "usage_today": observability.usage_today(db, current_user.id),
        "runs": [
            {
                "step": r.step,
                "agent": r.agent,
                "status": r.status,
                "latency_ms": r.latency_ms,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in runs
        ],
    }
