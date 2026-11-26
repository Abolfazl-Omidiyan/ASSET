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
    artifact: dict[str, Any] | None = None    # "mcq" (options to pick) or "word_order" (shuffled words to drag into order).
    kind: str = "mcq"
    questions: list[Question] = Field(default_factory=list)


class PlanStage(BaseModel):
    """One stage of a teacher's lesson plan (warm-up, presentation, …)."""

    name: str
    interaction: str = ""  # e.g. "whole class", "pairs", "individual"
    minutes: int | None = None
    teacher_action: str = ""
    learner_activity: str = ""
    # Concept-checking / comprehension / eliciting questions for this stage.
    instructions: list[str] = Field(default_factory=list)


class PlanProblem(BaseModel):
    """A thing that can go wrong in class and the plan's answer to it."""

    problem: str
    fallback: str = ""


class LessonPlan(BaseModel):
    """A complete classroom document for teachers (not a student activity).

    Rendered as a structured card in the chat; every field is a section of the
    plan a teacher would actually take into class.
    """

    title: str = "Lesson Plan"
    description: str = ""
    text_response: str = ""  # one-paragraph colleague-style summary
    kind: str = "lesson_plan"
    level: str = ""
    duration_minutes: int | None = None
    objectives: list[str] = Field(default_factory=list)
    materials: list[str] = Field(default_factory=list)
    stages: list[PlanStage] = Field(default_factory=list)
    board_plan: list[str] = Field(default_factory=list)
    assessment: list[str] = Field(default_factory=list)
    anticipated_problems: list[PlanProblem] = Field(default_factory=list)
    extension: list[str] = Field(default_factory=list)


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
