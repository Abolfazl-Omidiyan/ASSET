"""Chat schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.quiz import PublicQuiz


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
    """Response returned by the tutor agent for a single turn.

    ``quiz`` is answer-key-free: the client submits answers to
    ``POST /api/v1/quiz/practice/{question_id}/answer`` for server grading.
    """

    sender: str = "agent"
    text: str
    quiz: PublicQuiz | None = None
    meta: dict[str, Any] | None = None
