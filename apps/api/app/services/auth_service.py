"""Authentication service: registration, login, token issue/refresh."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import SignupRequest, TokenPair


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.lower()))


def _is_bootstrap_admin(email: str) -> bool:
    return email.lower() in {e.lower() for e in settings.admin_emails}


def register_user(db: Session, payload: SignupRequest) -> User:
    if get_user_by_email(db, payload.email):
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(
        name=payload.name,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        role="admin" if _is_bootstrap_admin(payload.email) else payload.role,
        level=payload.level,
        goals=payload.goals,
        interests=payload.interests,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    user = get_user_by_email(db, email)
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )
    # Keep bootstrap admins promoted (e.g. after an ADMIN_EMAILS change).
    if user.role != "admin" and _is_bootstrap_admin(user.email):
        user.role = "admin"
        db.commit()
        db.refresh(user)
    return user


def issue_tokens(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_access_token(user.id),
        refresh_token=create_refresh_token(user.id),
        expires_in=settings.access_token_ttl_min * 60,
    )


def refresh_tokens(db: Session, refresh_token: str) -> tuple[TokenPair, User]:
    try:
        payload = decode_token(refresh_token, expected_type="refresh")
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid refresh token: {exc}"
        ) from exc

    user = db.get(User, int(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=401, detail="User no longer exists")
    return issue_tokens(user), user
