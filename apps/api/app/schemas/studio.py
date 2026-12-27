"""Schemas for the persistent AI Studio project foundation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.game import GameAnswer

StudioProjectStatus = Literal["draft", "active", "archived"]


class StudioProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content_module_id: int | None = None
    # Phase 9C-1: "artifact" (default, existing pipeline) or "app" (builder).
    kind: Literal["artifact", "app"] = "artifact"
    # Optional existing chat session. When omitted, the server creates one.
    chat_session_id: str | None = Field(default=None, min_length=1, max_length=100)
    status: StudioProjectStatus = "draft"


class StudioProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    status: StudioProjectStatus | None = None
    content_module_id: int | None = None


class StudioProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    content_module_id: int | None
    kind: str = "artifact"
    current_app_version_id: int | None = None
    chat_session_id: str
    title: str
    status: str
    # Accumulated requirement state (owner-scoped, read-only).
    requirements: dict | None = None
    created_at: datetime
    updated_at: datetime


class StudioMessageCreate(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class StudioStreamRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=100)


class StudioJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: int
    owner_id: int
    user_message_id: int
    job_type: str
    status: str
    idempotency_key: str
    base_module_id: int | None
    base_version_id: int | None
    result_module_id: int | None
    result_version_id: int | None
    error_code: str | None
    error_message: str | None
    attempt_count: int
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class StudioJobEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    event_type: str
    payload: dict
    created_at: datetime
    # True on the first returned event when retention purged older events
    # after the client's cursor: those events were NOT delivered — the
    # client must rely on durable job status (GET /jobs/{id}) instead.
    cursor_gap: bool = False


class StudioVersionOut(BaseModel):
    id: int
    version_number: int
    description: str | None
    created_at: datetime
    is_current: bool
    is_published: bool
    origin: str
    job_id: str | None = None
    job_status: str | None = None


class StudioVersionDetailOut(StudioVersionOut):
    module_id: int
    module_type: str
    artifact: dict | None = None


class StudioVersionRestoreOut(BaseModel):
    module_id: int
    previous_version_id: int
    new_version_id: int
    new_version_number: int
    artifact: dict | None = None


StudioStreamEventName = Literal[
    "status",
    "delta",
    "plan",
    "clarification",
    "artifact",
    "version",
    "preview_ready",
    "error",
    "done",
    "files",
    "build",
]


class StudioAppVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    version_number: int
    template_version: str
    artifact_key: str | None = None
    build_status: str
    description: str | None = None
    is_current: bool = False
    created_at: datetime


class StudioAppFileOut(BaseModel):
    path: str
    sha256: str
    size_bytes: int
    content: str


class StudioAppSourceEditRequest(BaseModel):
    """Direct source edits (T3-A): path -> new UTF-8 text content.

    Path/content allowlists are enforced server-side in the builder service
    (src/ only, size caps); this schema only bounds the request shape.
    """

    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=8, max_length=128)
    edits: dict[str, str] = Field(min_length=1, max_length=20)


class StudioAppAttemptSubmit(BaseModel):
    """Learner attempt report for a published built app (T2-B1).

    Scores are client-reported and unverified by design — the answer key
    lives in generated code, so the server records these without claiming
    correctness (see StudioAppAttempt). Extra fields are rejected.
    """

    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=8, max_length=128)
    completed: bool
    client_score: int = Field(ge=0, le=100000)
    client_max_score: int | None = Field(default=None, ge=0, le=100000)
    payload: dict | None = None


class StudioAppGradedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    round_index: int = Field(ge=0, le=10000)
    answer: GameAnswer


class StudioAppGradedAttemptSubmit(BaseModel):
    """Learner answers (never scores) for server-side grading (T2-B2)."""

    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=8, max_length=128)
    answers: list[StudioAppGradedAnswer] = Field(min_length=1, max_length=100)


class StudioMessageOut(BaseModel):
    id: int
    sender: str
    text: str
    created_at: datetime | None = None
