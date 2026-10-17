"""Progress / analytics schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class MasteryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    skill: str
    score: int
    attempts: int
    correct: int
    updated_at: datetime | None = None


class AttemptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    skill: str | None = None
    given_answer: str | None = None
    is_correct: bool
    created_at: datetime | None = None


class ProgressOut(BaseModel):
    total_attempts: int = 0
    correct_attempts: int = 0
    accuracy: int = 0
    streak: int = 0
    xp: int = 0
    skills: list[MasteryOut] = []


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    weakness_identified: str | None = None
    successful_strategy: str | None = None
    interaction_count: int = 0
    updated_at: datetime | None = None


class RecordAttemptRequest(BaseModel):
    skill: str | None = Field(default=None, max_length=100)
    is_correct: bool = False
    given_answer: str | None = Field(default=None, max_length=1000)
    session_id: str | None = Field(default=None, max_length=100)
    module_id: int | None = None
    module_question_id: int | None = None


class FocusSkillOut(BaseModel):
    """A weak skill with a concrete, level-appropriate practice suggestion."""

    skill: str
    score: int
    correct: int
    attempts: int
    tip: str
    practice_prompt: str


class MissedAttemptOut(BaseModel):
    id: int
    skill: str | None = None
    given_answer: str | None = None
    created_at: datetime | None = None


class AnalysisOut(BaseModel):
    """The agent's review of the learner's performance: failure summary + advice."""

    has_data: bool = False
    accuracy: int = 0
    total_attempts: int = 0
    correct_attempts: int = 0
    summary: str = ""
    focus_skills: list[FocusSkillOut] = []
    recent_misses: list[MissedAttemptOut] = []
    next_best_prompt: str | None = None
