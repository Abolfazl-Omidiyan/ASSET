"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core import cache
from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.auth import (
    AccessTokenOut,
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    SignupRequest,
)
from app.schemas.user import UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> User:
    return auth_service.register_user(db, payload)


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)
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

    access, refresh = auth_service.issue_credentials(user)
    # The refresh JWT rides as an httpOnly cookie — never in the body.
    auth_service.set_refresh_cookie(response, refresh)
    return AuthResponse(tokens=access, user=UserOut.model_validate(user))


@router.post("/refresh", response_model=AccessTokenOut)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    payload: RefreshRequest | None = None,
) -> AccessTokenOut:
    """Rotate credentials: validate the refresh token, then issue a new pair.

    The browser sends the refresh token as the httpOnly ``asset_refresh``
    cookie (set at login/refresh). Non-browser clients may still POST it inline
    in ``{"refresh_token": "..."}`` (legacy local variant). A fresh refresh
    cookie is always set so the session slides forward.
    """
    token = request.cookies.get(settings.refresh_cookie_name) or (
        payload.refresh_token if payload else ""
    )
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token (no cookie and no body token)",
        )
    access, new_refresh, _user = auth_service.refresh_credentials(db, token)
    auth_service.set_refresh_cookie(response, new_refresh)
    return access


@router.post("/logout")
def logout(response: Response) -> dict[str, str]:
    # Stateless JWT: the client discards its access token; the server clears
    # the httpOnly refresh cookie so the browser session is truly gone.
    auth_service.clear_refresh_cookie(response)
    return {"message": "Logged out"}


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user
