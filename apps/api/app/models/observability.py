"""Observability: one row per agent step, plus cost accounting.

Doubles as the per-user daily LLM-call ledger used to enforce the cost ceiling.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    flow: Mapped[str] = mapped_column(String(50), default="agent", nullable=False)
    step: Mapped[str] = mapped_column(String(50), nullable=False)
    agent: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="ok", nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    module_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 1 when this step consumed an LLM call (counts toward the daily quota).
    billable: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON blob
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False, index=True
    )
