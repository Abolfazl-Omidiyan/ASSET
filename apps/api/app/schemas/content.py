"""Content module schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.game import GameAnswer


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
    # Set for learner views (the version they are reading) and for owners when
    # the module has a published version.
    published_version_id: int | None = None
    # Owner/admin working version. Never exposed on learner-safe views.
    current_version_id: int | None = None


class GenerateContentRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    # listening = agent-curated audio card (deterministic, no LLM call).
    # flashcard = spaced-repetition front/back pairs.
    module_type: str = Field(default="quiz", pattern="^(quiz|game|lesson|reading|listening|flashcard|mini_app|video)$")
    level: str = Field(default="Intermediate")
    # Listening filters (ignored for other module types).
    length: str | None = Field(default=None, pattern="^(short|medium|long|any)$")
    subject: str | None = Field(default=None, max_length=50)
    # Optional catalogue ID for game generation (e.g. "vocab.word_matching").
    game_type: str | None = Field(default=None, max_length=100)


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
    # The exact version the response was built from. Assessment start echoes it
    # back so a republish between retrieval and start returns 409 instead of
    # silently pinning a different version.
    published_version_id: int


class GameRoundSubmission(BaseModel):
    """One learner response for one published game round.

    ``extra="forbid"`` is deliberate: a client cannot smuggle an
    ``is_correct`` flag or a score into grading.
    """

    model_config = ConfigDict(extra="forbid")

    answer: GameAnswer
    # The version the learner displayed when the round was retrieved. Grading
    # must never silently move to a newer publication.
    published_version_id: int = Field(gt=0)

    @field_validator("answer")
    @classmethod
    def _bound_mapping_keys(cls, value):
        if isinstance(value, dict) and any(len(key) > 100 for key in value):
            raise ValueError("answer mapping keys are too long")
        return value


class GameRoundResult(BaseModel):
    """The only information a learner client needs after a submission."""

    round_index: int
    is_correct: bool
    points_awarded: int
    total_rounds: int


class AssessmentStartRequest(BaseModel):
    published_version_id: int


class AssessmentAnswerIn(BaseModel):
    """One submitted answer.

    Extra client fields are ignored: ``score``/``is_correct`` can never reach
    grading or the stored answer record.
    """

    model_config = ConfigDict(extra="ignore")

    question_id: str | int
    answer: str = Field(default="", max_length=2000)


class AssessmentSubmitRequest(BaseModel):
    answers: list[AssessmentAnswerIn] = Field(default_factory=list, max_length=500)


class AssessmentQuestionResultOut(BaseModel):
    question_id: str
    given: str | None = None
    correct: bool


class AssessmentResultOut(BaseModel):
    score: float
    correct: int
    total: int
    results: list[AssessmentQuestionResultOut] = Field(default_factory=list)


class AssessmentStartOut(BaseModel):
    attempt_id: int
    status: str
    published_version_id: int


class AssessmentAttemptOut(BaseModel):
    attempt_id: int
    status: str
    score: float | None = None
    result: AssessmentResultOut | None = None


class PublishRequest(BaseModel):
    status: str = Field(default="published", pattern="^(draft|pending|published)$")
