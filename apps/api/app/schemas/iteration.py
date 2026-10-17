"""Self-improvement (8C/8D) schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class PromptVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None  # None => the in-code default (not persisted)
    key: str
    version: int
    template: str
    notes: str | None = None
    active: bool = False
    created_at: datetime | None = None


class PromptCreate(BaseModel):
    key: str
    template: str
    notes: str | None = None
    activate: bool = True


class PromptActivate(BaseModel):
    key: str
    version: int


class PolicyOut(BaseModel):
    id: int
    version: int
    params: dict[str, Any]
    note: str | None = None
    active: bool
    created_at: datetime | None = None


class PolicyActionOut(BaseModel):
    id: int | None
    active: bool = True


class PolicyUpdate(BaseModel):
    params: dict[str, Any]
    note: str | None = None
    activate: bool = True


class EvalCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    p_level: str
    p_role: str
    input_text: str
    expect_kind: str | None = None
    expect_contains: str | None = None
    active: bool


class RunEvalsRequest(BaseModel):
    limit: int | None = None
    judge: bool = False


class FeedbackCreate(BaseModel):
    kind: Literal["thumb_up", "thumb_down", "explain_again"]
    skill: str | None = None
    context: dict[str, Any] | None = None


class FeedbackEventOut(BaseModel):
    id: int
    kind: str
    skill: str | None = None
    context: dict[str, Any] | None = None
    created_at: datetime | None = None


class DecideRequest(BaseModel):
    proposal_id: int
    decision: Literal["apply", "reject"]
    # For prompt suggestions: the human-approved rewritten template.
    template: str | None = None
    notes: str | None = None


class PromptActionOut(BaseModel):
    id: int | None
    key: str
    version: int
    active: bool
