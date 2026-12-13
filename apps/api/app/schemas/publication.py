"""Immutable publication snapshot schema (Phase 1D).

A ``ContentModuleVersion`` owns one artifact (``artifact_json``) and one
snapshot (``snapshot_json``). The snapshot captures the learner-visible module
metadata and question rows at publication time so retrieval never has to mix a
published artifact with mutable module state.

The snapshot deliberately does NOT duplicate ``artifact_json``: the version row
is the pairing, and both are read together by the publication helpers.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SNAPSHOT_SCHEMA_VERSION = 1


class PublishedQuestion(BaseModel):
    """A private server-side copy of one ModuleQuestion row."""

    model_config = ConfigDict(extra="forbid")

    id: int
    position: int = 0
    question: str
    options: list[str] = Field(default_factory=list)
    answer: str = ""
    explanation: str | None = None
    skill: str | None = None


class PublishedModuleSnapshot(BaseModel):
    """Learner-visible module state frozen at publication time."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = SNAPSHOT_SCHEMA_VERSION
    module_id: int
    title: str
    module_type: str
    level: str
    topic: str | None = None
    body: str | None = None
    summary: str | None = None
    confidence: float = 0.0
    created_by: int
    created_at: datetime | None = None
    questions: list[PublishedQuestion] = Field(default_factory=list)
