"""Quiz schemas shared by chat practice and published content modules.

The *public* shapes deliberately omit the answer key and explanations: grading
happens server-side (see :mod:`app.services.quiz_service`).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.progress import MasteryOut


class PublicQuestion(BaseModel):
    """A question as safe to hand to a learner (no answer/explanation)."""

    id: int
    question: str
    options: list[str] = Field(default_factory=list)
    skill: str | None = None
    position: int = 0
    source: str = "practice"  # "practice" (chat) | "module" (published content)


class PublicQuiz(BaseModel):
    title: str = "Interactive Practice"
    description: str = ""
    # "mcq" (multiple choice) or "word_order" (drag-and-drop sentence builder).
    kind: str = "mcq"
    questions: list[PublicQuestion] = Field(default_factory=list)


class GradeRequest(BaseModel):
    selected: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=100)


class ModuleGradeRequest(GradeRequest):
    """Module practice is graded against the published version the learner saw."""

    published_version_id: int


class GradeResult(BaseModel):
    """Outcome of server-side grading for a single question."""

    question_id: int
    source: str
    is_correct: bool
    correct_answer: str
    # True when the answer was accepted as a valid *alternative* order rather than
    # an exact match of the stored key (word-order exercises).
    accepted_alternative: bool = False
    explanation: str | None = None
    skill: str | None = None
    mastery: MasteryOut | None = None
    level: str
    level_changed: bool = False
    xp_awarded: int = 0
