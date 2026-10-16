"""Chat schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.agent import AgentPayload


class ChatMessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    session_id: str = Field(default="main_session", max_length=100)


class ChatMessageOut(BaseModel):
    sender: str
    text: str
    created_at: str | None = None


class SessionSummary(BaseModel):
    session_id: str
    title: str


class TutorReply(BaseModel):
    """Response returned by the tutor agent for a single turn."""

    sender: str = "agent"
    text: str
    quiz: AgentPayload | None = None
    meta: dict[str, Any] | None = None
