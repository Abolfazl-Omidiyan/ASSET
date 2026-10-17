"""Phase 8C/8D self-improvement models.

The platform's continuous-improvement loop:

- **8D — Feedback capture**: ``FeedbackEvent`` stores explicit 👍/👎 and
  "explain again" signals (plus free-form context) from the chat UI.
- **8C — Self-improvement loop**:
  * ``PromptVersion`` — prompts are versioned DB rows, not hardcoded strings;
    the active version is rendered at request time (activation is reversible).
  * ``PolicyVersion`` — small, auditable policy parameters (per-skill focus
    bias) the directive builder folds into activity turns.
  * ``EvalCase`` / ``EvalRun`` — golden scenarios scored on every eval run so
    prompt/policy changes are guarded by a measurable trend.
  * ``ImprovementProposal`` — mined from production signals; *safe* ones
    (policy focus) apply automatically, *unsafe* ones (prompt rewrites) need
    a human decision. Everything is versioned and reversible.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PromptVersion(Base):
    """A versioned prompt template (e.g. key="tutor.persona", version=2).

    Templates use ``str.format`` slots ({name}, {level}, …). The active row per
    key is what the request path renders; rows with fewer slots than the
    current code expects are refused at activation (slot check), so an
    incompatible template cannot ship.
    """

    __tablename__ = "prompt_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    key: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    template: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False, index=True
    )


class PolicyVersion(Base):
    """A versioned set of agent-policy parameters (JSON blob).

    The single active row feeds the deterministic directive builder. Today:
    ``difficulty_bias`` — {skill: 0..0.5} — repeated when a skill is measurably
    weak so generated activities weight it more heavily. History is kept and
    activation can be reverted, which is what makes auto-application safe.
    """

    __tablename__ = "policy_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    params: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    proposal_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, index=True
    )  # set when auto-applied from an ImprovementProposal
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False, index=True
    )


class EvalCase(Base):
    """A golden scenario the tutor must handle identically run-to-run."""

    __tablename__ = "eval_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Persona injected into the orchestrator call.
    p_level: Mapped[str] = mapped_column(String(50), nullable=False, default="Beginner")
    p_name: Mapped[str] = mapped_column(String(100), nullable=False, default="Eval Learner")
    p_role: Mapped[str] = mapped_column(String(20), nullable=False, default="learner")
    p_goals: Mapped[str | None] = mapped_column(Text, nullable=True)
    p_interests: Mapped[str | None] = mapped_column(Text, nullable=True)
    p_memory: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Turn input + expectations.
    input_text: Mapped[str] = mapped_column(Text, nullable=False)
    # "mcq" | "word_order" | None (None => conversational text turn, no quiz).
    expect_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Case-insensitive substrings that must appear in title/body/questions.
    expect_contains: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class EvalRun(Base):
    """One execution of one EvalCase with its deterministic check results."""

    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("eval_cases.id"), nullable=False, index=True
    )
    passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    # Deterministic checks: [{"check": str, "passed": bool, "detail": str}].
    checks: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    # Optional LLM-judge verdict (0-10) when enabled on the run.
    judge_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False, index=True
    )


class FeedbackEvent(Base):
    """An 8D signal from the learner (explicit thumb/retry or implicit note)."""

    __tablename__ = "feedback_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    learner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    # thumb_up | thumb_down | explain_again
    kind: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    skill: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    # {"session_id": "...", "excerpt": "...", "message_id": 12}
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, nullable=False, index=True
    )


class ImprovementProposal(Base):
    """A mined, audited suggestion — auto-applied when safe, review-gated if not."""

    __tablename__ = "improvement_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # policy_focus (safe, auto-applies) | prompt_suggestion (needs review)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    # Evidence the mining found: skill scores, error memories, thumbs-downs.
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON object
    # Payload for the human decision: {"skill": ..., "bias": ...} or
    # {"key": "tutor.persona", "template": "..."}.
    payload: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON object
    # proposed | applied_automatically | applied | rejected
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="proposed")
    # Extra params a teacher added when applying a prompt suggestion.
    applied_prompt_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    applied_policy_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    decided_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
