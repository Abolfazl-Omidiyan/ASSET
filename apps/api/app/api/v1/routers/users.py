"""Current-user profile endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.account import AccountDeleted
from app.schemas.user import UserOut, UserUpdate
from app.services import account_service, audit, proficiency_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    data = payload.model_dump(exclude_unset=True)

    # A level change is a deliberate act: pin it by default so the adaptive
    # engine cannot silently undo the choice. An explicit level_locked value
    # (including False to hand control back) always wins.
    if "level" in data and "level_locked" not in data:
        data["level_locked"] = True

    for field, value in data.items():
        setattr(current_user, field, value)
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return current_user


@router.get("/me/export")
def export_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Download everything ASSET holds about the caller as a JSON document."""
    payload = account_service.export_user(db, current_user)
    audit.record(
        db,
        actor_id=current_user.id,
        action="user.exported",
        target_type="user",
        target_id=current_user.id,
    )
    return payload


@router.post("/proficiency-test/generate")
def generate_proficiency_test(
    current_user: User = Depends(get_current_user),
) -> dict:
    """Generate a 15-question proficiency test (5 per level)."""
    questions = proficiency_service.generate_test()
    return {"questions": questions}


@router.post("/proficiency-test/score")
def score_proficiency_test(
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Score the test and set the learner's level."""
    answers = payload.get("answers", [])
    level = proficiency_service.score_test(answers)
    current_user.level = level
    current_user.level_locked = True
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return {"level": level, "message": f"Your level has been set to {level}."}


@router.delete("/me", response_model=AccountDeleted)
def delete_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountDeleted:
    """Erase the caller's account and personal data (irreversible)."""
    erased = account_service.erase_user(db, current_user)
    return AccountDeleted(erased=erased)

