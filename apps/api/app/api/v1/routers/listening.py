"""Listening-lab endpoints: the listening agent picks a track, the learner plays."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.services import listening_service

router = APIRouter(prefix="/listening", tags=["listening"])


@router.post("/start")
def start_listening(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """The listening agent's pick for this learner, right now.

    Returns the track (mp3 to stream), a 3-question comprehension quiz whose
    answers stay server-side (graded on ``/quiz/practice/{id}/answer``), and the
    reasoned "why this track" line so the choice is auditable to the learner.
    """
    return listening_service.start(db, current_user)
