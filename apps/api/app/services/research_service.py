"""Research service — admin-only case-study data: transcripts and dataset exports.

Everything here is a read-only projection of tables that already store the full
learning activity (chat_history, attempts, agent_runs, feedback_events,
skill_mastery, content_modules). Two access modes:

* identified  — every participant email/name attached (admin working view);
* anonymize   — participants become stable pseudonyms (``P001…``, by signup
  order) and directly identifying fields are dropped, for publishable research.

Neither mode ever includes credentials: ``password_hash`` and tokens are never
part of any export. Every research read is audited by the calling router.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.chat import ChatHistory
from app.models.content import ContentModule
from app.models.iteration import FeedbackEvent
from app.models.observability import AgentRun
from app.models.progress import Attempt, SkillMastery
from app.models.user import User

EXPORT_SCHEMA_VERSION = 1


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _parse_json(raw: str | None) -> object | None:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return raw


def pseudonym_map(db: Session) -> dict[int, str]:
    """Stable pseudonyms in signup order: user id 1 → P001, user id 2 → P002…"""
    users = list(db.scalars(select(User).order_by(User.id)).all())
    return {u.id: f"P{index:03d}" for index, u in enumerate(users, start=1)}


def _participant_row(db: Session, user: User, anonymize: bool) -> dict[str, object]:
    base: dict[str, object] = {
        "participant_id": f"U{user.id}",
        "role": user.role,
        "level": user.level,
        "created_at": _iso(user.created_at),
    }
    if anonymize:
        ids = pseudonym_map(db)
        base["participant_id"] = ids[user.id]
        return base
    base |= {
        "name": user.name,
        "email": user.email,
        "goals": user.goals,
        "interests": user.interests,
    }
    return base


def user_transcript(db: Session, user_id: int) -> list[ChatHistory]:
    """Every chat message one person exchanged with the agent, oldest first."""
    return list(
        db.scalars(
            select(ChatHistory)
            .where(ChatHistory.learner_id == user_id)
            .order_by(ChatHistory.created_at, ChatHistory.id)
        ).all()
    )


def export_dataset(db: Session, anonymize: bool = False) -> dict[str, object]:
    """The complete research dataset: everything everyone did with the agent."""
    pmap = pseudonym_map(db) if anonymize else {}

    def pid(user_id: int | None) -> str | None:
        if user_id is None:
            return None
        return pmap.get(user_id, f"U{user_id}")

    users = list(db.scalars(select(User).order_by(User.id)).all())
    participants = [_participant_row(db, u, anonymize) for u in users]

    conversations = [
        {
            "participant": pid(row.learner_id),
            "session_id": row.session_id,
            "sender": row.sender,
            "kind": row.kind,
            "text": row.text,
            "quiz_group": row.quiz_group,
            "created_at": _iso(row.created_at),
        }
        for row in db.scalars(
            select(ChatHistory).order_by(ChatHistory.created_at, ChatHistory.id)
        ).all()
    ]

    attempts = [
        {
            "participant": pid(row.learner_id),
            "session_id": row.session_id,
            "module_id": row.module_id,
            "module_question_id": row.module_question_id,
            "skill": row.skill,
            "given_answer": row.given_answer,
            "is_correct": bool(row.is_correct),
            "created_at": _iso(row.created_at),
        }
        for row in db.scalars(
            select(Attempt).order_by(Attempt.created_at, Attempt.id)
        ).all()
    ]

    agent_runs = [
        {
            "participant": pid(row.user_id),
            "flow": row.flow,
            "step": row.step,
            "agent": row.agent,
            "status": row.status,
            "latency_ms": row.latency_ms,
            "prompt_tokens": row.prompt_tokens,
            "completion_tokens": row.completion_tokens,
            "billable": bool(row.billable),
            "module_id": row.module_id,
            "detail": _parse_json(row.detail),
            "created_at": _iso(row.created_at),
        }
        for row in db.scalars(
            select(AgentRun).order_by(AgentRun.created_at, AgentRun.id)
        ).all()
    ]

    feedback = [
        {
            "participant": pid(row.learner_id),
            "kind": row.kind,
            "skill": row.skill,
            "context": row.context,
            "created_at": _iso(row.created_at),
        }
        for row in db.scalars(
            select(FeedbackEvent).order_by(FeedbackEvent.created_at, FeedbackEvent.id)
        ).all()
    ]

    mastery = [
        {
            "participant": pid(row.learner_id),
            "skill": row.skill,
            "score": row.score,
            "attempts": row.attempts,
            "correct": row.correct,
            "last_practiced_at": _iso(row.last_practiced_at),
            "updated_at": _iso(row.updated_at),
        }
        for row in db.scalars(select(SkillMastery).order_by(SkillMastery.id)).all()
    ]

    modules = [
        {
            "module_id": row.id,
            "title": row.title,
            "module_type": row.module_type,
            "level": row.level,
            "status": row.status,
            "confidence": row.confidence,
            "author": pid(row.created_by),
            "created_at": _iso(row.created_at),
        }
        for row in db.scalars(select(ContentModule).order_by(ContentModule.id)).all()
    ]

    sections = {
        "participants": len(participants),
        "conversations": len(conversations),
        "attempts": len(attempts),
        "agent_runs": len(agent_runs),
        "feedback_events": len(feedback),
        "skill_mastery": len(mastery),
        "modules": len(modules),
    }
    return {
        "meta": {
            "export_schema_version": EXPORT_SCHEMA_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "anonymized": anonymize,
            "counts": sections,
            "note": (
                "Participants use stable signup-order pseudonyms; identifying "
                "fields are omitted."
                if anonymize
                else "Identified export for administrative review — handle as "
                "personal data under your privacy policy."
            ),
        },
        "participants": participants,
        "conversations": conversations,
        "attempts": attempts,
        "agent_runs": agent_runs,
        "feedback_events": feedback,
        "skill_mastery": mastery,
        "modules": modules,
    }
