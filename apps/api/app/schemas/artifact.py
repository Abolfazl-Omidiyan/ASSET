"""Typed, format-specific artifacts for Agent Studio modules."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, Field

class MiniAppArtifact(BaseModel):
    type: Literal["mini_app"] = "mini_app"
    title: str
    description: str = ""
    objectives: list[str] = Field(default_factory=list)
    instructions: str = ""
    visual: dict[str, Any] = Field(default_factory=dict)
    vocabulary: list[dict[str, str]] = Field(default_factory=list)
    task: str = ""
    model_answer: str = ""
    feedback_criteria: list[str] = Field(default_factory=list)

class Flashcard(BaseModel):
    front: str
    back: str
    example: str = ""
    difficulty: str = ""

class FlashcardArtifact(BaseModel):
    type: Literal["flashcard"] = "flashcard"
    title: str
    cards: list[Flashcard] = Field(default_factory=list)

class GameChallenge(BaseModel):
    prompt: str
    answer: str
    hint: str = ""

class GameArtifact(BaseModel):
    type: Literal["game"] = "game"
    game_type: str = "vocabulary_challenge"
    title: str
    rules: str = ""
    rounds: list[GameChallenge] = Field(default_factory=list)
    scoring: str = ""
    completion: str = ""

class QuizQuestion(BaseModel):
    id: str
    question: str
    options: list[str] = Field(default_factory=list)
    answer: str
    explanation: str = ""
    skill: str = ""

class QuizArtifact(BaseModel):
    type: Literal["quiz"] = "quiz"
    title: str
    questions: list[QuizQuestion] = Field(default_factory=list)
    scoring: str = ""

class ExamSection(BaseModel):
    title: str
    instructions: str = ""
    questions: list[QuizQuestion] = Field(default_factory=list)

class ExamArtifact(BaseModel):
    type: Literal["exam"] = "exam"
    title: str
    time_limit_minutes: int | None = None
    sections: list[ExamSection] = Field(default_factory=list)
    scoring: str = ""

Artifact = MiniAppArtifact | FlashcardArtifact | GameArtifact | QuizArtifact | ExamArtifact