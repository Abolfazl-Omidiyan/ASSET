"""Current-user profile endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.account import AccountDeleted
from app.schemas.user import UserOut, UserUpdate
from app.services import account_service, audit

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

    # Choosing a level is a deliberate act: pin it so the adaptive engine does not
    # quietly undo the choice on the learner's next submission. Sending
    # ``level_locked`` explicitly still wins, which is how the UI hands control
    # back to automatic adjustment.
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


@router.delete("/me", response_model=AccountDeleted)
def delete_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AccountDeleted:
    """Erase the caller's account and personal data (irreversible)."""
    erased = account_service.erase_user(db, current_user)
    return AccountDeleted(erased=erased)

