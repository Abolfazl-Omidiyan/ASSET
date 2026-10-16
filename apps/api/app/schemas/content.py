"""Content module schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    question: str
    options: list[str] = Field(default_factory=list)
    answer: str
    explanation: str | None = None


class ModuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    module_type: str
    level: str
    topic: str | None = None
    body: str | None = None
    summary: str | None = None
    confidence: float = 0.0
    status: str
    created_by: int
    created_at: datetime | None = None
    questions: list[QuestionOut] = Field(default_factory=list)


class GenerateContentRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    module_type: str = Field(default="quiz", pattern="^(quiz|game|lesson)$")
    level: str = Field(default="Intermediate")


class PublishRequest(BaseModel):
    status: str = Field(default="published", pattern="^(draft|pending|published)$")
