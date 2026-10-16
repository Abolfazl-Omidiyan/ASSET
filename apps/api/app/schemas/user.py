"""User schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    role: str
    level: str
    # The learner has pinned this level; the adaptive engine will not move it.
    level_locked: bool = False
    goals: str | None = None
    interests: str | None = None
    created_at: datetime | None = None


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    level: Literal["Beginner", "Intermediate", "Advanced"] | None = None
    level_locked: bool | None = None
    goals: str | None = Field(default=None, max_length=1000)
    interests: str | None = Field(default=None, max_length=1000)
