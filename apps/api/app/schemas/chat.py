"""Chat schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.schemas.agent import LessonPlan
from app.schemas.quiz import PublicQuiz

# ~1.5 MB binary → ~2M base64 chars. Keeps a photo attachment from wedging a
# request body (and the LLM context) while remaining plenty for a snapshot.
MAX_ATTACHMENT_CHARS = 2_000_000


class ChatAttachmentIn(BaseModel):
    """An image the learner attached to their message (data URL)."""

    name: str = Field(max_length=200)
    mime: str = Field(max_length=100)
    data: str = Field(max_length=MAX_ATTACHMENT_CHARS)

    @field_validator("mime")
    @classmethod
    def _image_only(cls, value: str) -> str:
        mime = value.split(";")[0].strip().lower()
        if not mime.startswith("image/"):
            raise ValueError("Only image attachments are supported for now.")
        return mime

    @field_validator("data")
    @classmethod
    def _data_url(cls, value: str) -> str:
        if not value.startswith("data:"):
            raise ValueError("Attachment must be a data URL.")
        return value


class ChatMessageIn(BaseModel):
    # Teachers paste whole student essays (the feedback workflow) — the cap
    # exists to bound abuse, not to clip a classroom's homework: ~7 pages.
    text: str = Field(min_length=1, max_length=20000)
    session_id: str = Field(default="main_session", max_length=100)
    attachment: ChatAttachmentIn | None = None


class ChatAttachmentOut(BaseModel):
    name: str
    mime: str
    data: str

class ChatMessageOut(BaseModel):
    id: int | None = None
    sender: str
    text: str
    created_at: str | None = None
    attachments: list[ChatAttachmentOut] = []
    # Coarse display hint ("text" | "quiz" | "game" | "image" | "lesson_plan")
    # + the interactive card rebuilt from practice history, when this bubble
    # introduced one.
    kind: str | None = None
    quiz: PublicQuiz | None = None
    plan: LessonPlan | None = None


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
    plan: LessonPlan | None = None
    meta: dict[str, Any] | None = None
