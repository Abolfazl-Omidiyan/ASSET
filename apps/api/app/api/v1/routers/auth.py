"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core import cache
from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    SignupRequest,
    TokenPair,
)
from app.schemas.user import UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> User:
    return auth_service.register_user(db, payload)


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest, request: Request, db: Session = Depends(get_db)
) -> AuthResponse:
    # Throttle *failed* attempts per (email, client): successful logins never
    # consume the budget, so normal users are unaffected.
    client_ip = request.client.host if request.client else "unknown"
    limit_key = f"login_fail:{payload.email.lower()}:{client_ip}"
    if cache.is_limited(limit_key, settings.login_rate_limit):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
        )
    try:
        user = auth_service.authenticate(db, payload.email, payload.password)
    except HTTPException:
        cache.increment(limit_key, settings.login_rate_window_s)
        raise
    return AuthResponse(tokens=auth_service.issue_tokens(user), user=UserOut.model_validate(user))


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenPair:
    tokens, _user = auth_service.refresh_tokens(db, payload.refresh_token)
    return tokens


@router.post("/logout")
def logout() -> dict[str, str]:
    # Stateless JWT: the client discards its tokens. Kept for a consistent API.
    return {"message": "Logged out"}


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user
