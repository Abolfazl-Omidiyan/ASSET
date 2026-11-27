from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field

class ClarificationQuestion(BaseModel):
    id: str
    question: str
    optional: bool = False

class GenerationBrief(BaseModel):
    title: str = ""
    original_request: str
    audience: str = "learners"
    proficiency_level: str = "Intermediate"
    learning_objectives: list[str] = Field(default_factory=list)
    module_type: str = "quiz"
    activities: list[str] = Field(default_factory=list)
    assessment: str = ""
    feedback: str = ""
    assumptions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    clarification_questions: list[ClarificationQuestion] = Field(default_factory=list)
    status: str = "needs_clarification"  # needs_clarification | ready
    analysis_method: str = "llm"  # llm | deterministic

class RequirementsAnalyzeRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    module_type: str | None = None
    proficiency_level: str | None = None
    previous_brief: GenerationBrief | None = None
    answers: dict[str, str] | None = None

class RequirementsAnalyzeResponse(BaseModel):
    brief: GenerationBrief
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    status: str