"""Authentication schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field

Role = Literal["learner", "teacher", "admin"]
# Roles a user may self-select at signup. "admin" is granted only via bootstrap
# (ADMIN_EMAILS) or the CLI — never by the client.
SignupRole = Literal["learner", "teacher"]


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: SignupRole = "learner"
    level: Literal["Beginner", "Intermediate", "Advanced"] = "Beginner"
    goals: str | None = Field(default=None, max_length=1000)
    interests: str | None = Field(default=None, max_length=1000)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    # Legacy inline variant for non-browser clients (CLIs / test harnesses).
    # Browsers lean on the httpOnly cookie instead — see /auth/refresh.
    refresh_token: str = ""


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # access token lifetime in seconds


class AccessTokenOut(BaseModel):
    """What a browser client may hold: the short-lived access token only.

    The long-lived refresh token never appears in a response body — it is
    delivered as an httpOnly, SameSite=Lax cookie by the login/refresh
    endpoints.
    """

    access_token: str
    token_type: str = "bearer"
    expires_in: int  # access token lifetime in seconds


class AuthResponse(BaseModel):
    message: str = "Login successful"
    tokens: AccessTokenOut
    user: "UserOut"


from app.schemas.user import UserOut  # noqa: E402  (avoid circular import)

AuthResponse.model_rebuild()
