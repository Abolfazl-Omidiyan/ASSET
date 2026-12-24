"""Authentication service: registration, login, token issue/refresh."""

from __future__ import annotations

from fastapi import HTTPException, Response, status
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
from app.schemas.auth import AccessTokenOut, SignupRequest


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


def issue_credentials(user: User) -> tuple[AccessTokenOut, str]:
    """Issue a credential pair for a user.

    Returns ``(access_token_out, refresh_token_str)``. The caller (router) puts
    the access token in the response body and the refresh token into an
    httpOnly cookie — the browser never sees the refresh token in JavaScript.
    """
    access = AccessTokenOut(
        access_token=create_access_token(user.id),
        expires_in=settings.access_token_ttl_min * 60,
    )
    return access, create_refresh_token(user.id)


def set_refresh_cookie(response: Response, refresh_token: str) -> None:
    """Store the refresh JWT as an httpOnly, SameSite=Lax cookie.

    ``HttpOnly`` keeps it out of JavaScript (localStorage cannot be scraped),
    ``SameSite=Lax`` blocks the classic cross-site POST replay, and the lifetime
    matches the refresh-token TTL so the cookie outlives every access token.
    """
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=settings.refresh_token_ttl_days * 86400,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response) -> None:
    """Delete mirroring the issued cookie's attributes (path, HttpOnly,
    Secure per current config, SameSite=Lax, host-only/no Domain) so browsers
    reliably drop the cookie in both secure and non-secure configurations."""
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def refresh_credentials(
    db: Session, refresh_token: str
) -> tuple[AccessTokenOut, str, User]:
    """Validate a refresh token and mint a fresh rotated pair."""
    try:
        payload = decode_token(refresh_token, expected_type="refresh")
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid refresh token: {exc}"
        ) from exc

    user = db.get(User, int(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=401, detail="User no longer exists")
    access, new_refresh = issue_credentials(user)
    return access, new_refresh, user
