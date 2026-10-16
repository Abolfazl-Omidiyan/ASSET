"""Admin tooling schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.user import UserOut

AdminRole = Literal["learner", "teacher", "admin"]
AdminLevel = Literal["Beginner", "Intermediate", "Advanced"]


class AdminStats(BaseModel):
    total_users: int
    users_by_role: dict[str, int]
    total_modules: int
    modules_by_status: dict[str, int]
    published_modules: int
    total_attempts: int
    total_classes: int
    agent_runs_today: int
    tokens_today: int


class UpdateUserRequest(BaseModel):
    role: AdminRole | None = None
    level: AdminLevel | None = None


class UsageRow(BaseModel):
    day: str  # ISO date (UTC)
    runs: int
    prompt_tokens: int
    completion_tokens: int


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None = None
    action: str
    target_type: str | None = None
    target_id: str | None = None
    detail: str | None = None
    created_at: datetime | None = None


class AdminUserList(BaseModel):
    total: int
    items: list[UserOut] = Field(default_factory=list)
