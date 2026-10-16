"""Agent (LLM orchestration) schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.quiz import PublicQuiz


class Question(BaseModel):
    id: int | str | None = None
    question: str
    options: list[str] = Field(default_factory=list)
    answer: str = ""
    explanation: str = ""
    # Short mastery label ("Past Perfect", "Vocabulary", ...) used for analytics.
    skill: str | None = None


class AgentPayload(BaseModel):
    """Normalized agent output — always contains text plus optional questions."""

    title: str = "Interactive Practice"
    description: str = ""
    text_response: str = ""
    # "mcq" (options to pick) or "word_order" (shuffled words to drag into order).
    kind: str = "mcq"
    questions: list[Question] = Field(default_factory=list)


class GenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    level: str = "Beginner"
    role: str = "learner"
    content_type: str = "chat"
    chat_history: list[dict[str, Any]] = Field(default_factory=list)


class GenerateResponse(BaseModel):
    status: str = "success"
    text: str
    quiz: PublicQuiz | None = None
    meta: dict[str, Any] | None = None
