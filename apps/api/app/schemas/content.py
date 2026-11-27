"""Content module schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    question: str
    options: list[str] = Field(default_factory=list)
    # ``answer`` and ``explanation`` are withheld from learner payloads (None).
    answer: str | None = None
    explanation: str | None = None
    skill: str | None = None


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
    # Verifier output (score/issues/plan). Only exposed to teachers/admins.
    verification: dict[str, Any] | None = None
    questions: list[QuestionOut] = Field(default_factory=list)
    artifact: dict[str, Any] | None = None


class GenerateContentRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    # listening = agent-curated audio card (deterministic, no LLM call).
    # flashcard = spaced-repetition front/back pairs.
    module_type: str = Field(default="quiz", pattern="^(quiz|game|lesson|reading|listening|flashcard|mini_app|video)$")
    level: str = Field(default="Intermediate")
    # Listening filters (ignored for other module types).
    length: str | None = Field(default=None, pattern="^(short|medium|long|any)$")
    subject: str | None = Field(default=None, max_length=50)


class GenerateBatchStartOut(BaseModel):
    """202 response for the background Studio pipeline job."""

    job_id: str
    status: str
    progress: int
    stage: str


class GenerateBatchStatusOut(BaseModel):
    """Poll response Studio renders while the pipeline works."""

    job_id: str
    status: str  # running | done | error
    progress: int
    stage: str
    module_id: int | None = None
    module: ModuleOut | None = None
    error: str | None = None


class PublicActivityResponse(BaseModel):
    title: str
    module_type: str
    level: str
    body: str | None = None
    summary: str | None = None
    artifact: dict[str, Any] | None = None

class PublishRequest(BaseModel):
    status: str = Field(default="published", pattern="^(draft|pending|published)$")
