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


class UserUsageRow(BaseModel):
    """Per-user LLM + activity rollup for the admin console.

    Note: never includes tokens/passwords — only *counts* of tokens consumed.
    """

    user_id: int
    name: str
    email: str
    role: str
    level: str
    runs: int
    prompt_tokens: int
    completion_tokens: int
    tokens_total: int
    chat_messages: int
    attempts: int
    last_activity: datetime | None = None


class AgentRunOut(BaseModel):
    """One agent step as seen in the per-user run drilldown."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    flow: str
    step: str
    agent: str
    status: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    module_id: int | None = None
    detail: str | None = None
    created_at: datetime


class ConversationMessageOut(BaseModel):
    """One full chat message from a user's transcript (admin research view)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: str
    sender: str
    kind: str | None = None
    text: str
    quiz_group: str | None = None
    created_at: datetime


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
