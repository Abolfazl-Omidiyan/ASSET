"""Classroom schemas: classes, enrollments, assignments and analytics."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ClassCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class ClassJoin(BaseModel):
    join_code: str = Field(min_length=4, max_length=12)


class ClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    join_code: str
    teacher_id: int
    created_at: datetime | None = None
    learner_count: int = 0
    assignment_count: int = 0


class AssignModuleRequest(BaseModel):
    module_id: int
    due_at: datetime | None = None


class AssignmentOut(BaseModel):
    id: int
    class_id: int
    class_name: str
    module_id: int
    module_title: str
    module_type: str
    level: str
    due_at: datetime | None = None
    status: str
    created_at: datetime | None = None
    question_count: int = 0
    learner_count: int = 0
    completion_rate: int = 0


class AssignmentForStudent(BaseModel):
    id: int
    class_id: int
    class_name: str
    module_id: int
    module_title: str
    module_type: str
    level: str
    due_at: datetime | None = None
    status: str
    question_count: int
    attempts: int
    correct: int
    accuracy: int
    completed: bool


class RosterEntry(BaseModel):
    learner_id: int
    name: str
    email: str
    level: str
    attempts: int = 0
    correct: int = 0
    accuracy: int = 0


class SkillStat(BaseModel):
    skill: str
    learners: int
    avg_score: int
    attempts: int


class ItemDifficulty(BaseModel):
    question_id: int
    module_id: int
    module_title: str
    question: str
    skill: str | None = None
    attempts: int
    correct: int
    accuracy: int


class AtRiskStudent(BaseModel):
    learner_id: int
    name: str
    attempts: int
    accuracy: int
    weakest_skill: str | None = None


class ClassAnalytics(BaseModel):
    class_id: int
    name: str
    learner_count: int
    assignment_count: int
    total_attempts: int
    avg_accuracy: int
    completion_rate: int
    skills: list[SkillStat] = []
    hardest_items: list[ItemDifficulty] = []
    at_risk: list[AtRiskStudent] = []
    roster: list[RosterEntry] = []


class MyClassesOut(BaseModel):
    classes: list[ClassOut] = []
    assignments: list[AssignmentForStudent] = []
