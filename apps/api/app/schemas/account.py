"""Account data-rights schemas (export / erasure / retention)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AccountDeleted(BaseModel):
    message: str = "Account and personal data erased"
    erased: dict[str, int] = Field(default_factory=dict)


class PurgeResult(BaseModel):
    message: str = "Retention purge complete"
    purged: dict[str, int] = Field(default_factory=dict)
