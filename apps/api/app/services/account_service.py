"""Data-subject rights: full account export and irreversible erasure.

Implements a *generic* compliance baseline (no regime-specific rules): a user
can download everything held about them and can delete their account. Erasure
removes personal data and anonymizes operational records that must survive
(cost accounting / the audit trail).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.assessment_attempt import AssessmentAttempt
from app.models.audit import AuditLog
from app.models.chat import ChatHistory
from app.models.chat_attachment import ChatAttachment
from app.models.classroom import Assignment, Classroom, Enrollment
from app.models.content import ContentModule, ModuleQuestion
from app.models.content_job import ContentJob
from app.models.content_version import ContentModuleVersion
from app.models.iteration import (
    FeedbackEvent,
    ImprovementProposal,
    PolicyVersion,
    PromptVersion,
)
from app.models.observability import AgentRun
from app.models.practice import PracticeQuestion
from app.models.progress import AgentMemory, Attempt, LearnerAgentMemory, SkillMastery
from app.models.studio_job import StudioJob, StudioJobEvent
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import audit

EXPORT_SCHEMA_VERSION = 1


def _dt(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _maybe_json(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return value


def export_user(db: Session, user: User) -> dict[str, Any]:
    """Everything ASSET stores about ``user`` as a JSON-serialisable dict."""

    attempts = db.scalars(
        select(Attempt).where(Attempt.learner_id == user.id).order_by(Attempt.id)
    ).all()
    mastery = db.scalars(
        select(SkillMastery).where(SkillMastery.learner_id == user.id)
    ).all()
    memory = db.scalars(
        select(LearnerAgentMemory).where(LearnerAgentMemory.learner_id == user.id)
    ).all()
    agent_memories = db.scalars(
        select(AgentMemory).where(AgentMemory.learner_id == user.id).order_by(AgentMemory.id)
    ).all()
    chat = db.scalars(
        select(ChatHistory)
        .where(ChatHistory.learner_id == user.id)
        .order_by(ChatHistory.id)
    ).all()
    practice = db.scalars(
        select(PracticeQuestion).where(PracticeQuestion.learner_id == user.id)
    ).all()
    enrollments = db.scalars(
        select(Enrollment).where(Enrollment.learner_id == user.id)
    ).all()
    taught = db.scalars(select(Classroom).where(Classroom.teacher_id == user.id)).all()
    modules = db.scalars(
        select(ContentModule).where(ContentModule.created_by == user.id)
    ).all()
    runs = db.scalars(select(AgentRun).where(AgentRun.user_id == user.id)).all()
    audit_entries = db.scalars(select(AuditLog).where(AuditLog.actor_id == user.id)).all()

    return {
        "export_schema_version": EXPORT_SCHEMA_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "profile": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "level": user.level,
            "goals": user.goals,
            "interests": user.interests,
            "created_at": _dt(user.created_at),
        },
        "attempts": [
            {
                "id": a.id,
                "session_id": a.session_id,
                "module_id": a.module_id,
                "module_question_id": a.module_question_id,
                "skill": a.skill,
                "given_answer": a.given_answer,
                "is_correct": bool(a.is_correct),
                "created_at": _dt(a.created_at),
            }
            for a in attempts
        ],
        "skill_mastery": [
            {
                "id": m.id,
                "skill": m.skill,
                "score": m.score,
                "attempts": m.attempts,
                "correct": m.correct,
                "interval_days": m.interval_days,
                "ease": m.ease,
                "last_practiced_at": _dt(m.last_practiced_at),
                "due_at": _dt(m.due_at),
                "updated_at": _dt(m.updated_at),
            }
            for m in mastery
        ],
        "agent_memory": [
            {
                "id": mem.id,
                "weakness_identified": mem.weakness_identified,
                "successful_strategy": mem.successful_strategy,
                "interaction_count": mem.interaction_count,
                "updated_at": _dt(mem.updated_at),
            }
            for mem in memory
        ],
        "agent_memories": [
            {
                "id": mem.id,
                "kind": mem.kind,
                "content": mem.content,
                "skill": mem.skill,
                "importance": mem.importance,
                "source_ref": mem.source_ref,
                "tags": mem.tags,
                "uses": mem.uses,
                "last_used_at": _dt(mem.last_used_at),
                "created_at": _dt(mem.created_at),
            }
            for mem in agent_memories
        ],
        "chat_history": [
            {
                "id": c.id,
                "session_id": c.session_id,
                "sender": c.sender,
                "text": c.text,
                "created_at": _dt(c.created_at),
            }
            for c in chat
        ],
        "practice_questions": [
            {
                "id": p.id,
                "session_id": p.session_id,
                "position": p.position,
                "skill": p.skill,
                "question": p.question,
                "options": _maybe_json(p.options),
                "answer": p.answer,
                "explanation": p.explanation,
                "created_at": _dt(p.created_at),
            }
            for p in practice
        ],
        "enrolled_class_ids": [e.class_id for e in enrollments],
        "taught_classes": [
            {
                "id": c.id,
                "name": c.name,
                "description": c.description,
                "created_at": _dt(c.created_at),
            }
            for c in taught
        ],
        "authored_modules": [
            {
                "id": mod.id,
                "title": mod.title,
                "module_type": mod.module_type,
                "level": mod.level,
                "topic": mod.topic,
                "body": mod.body,
                "summary": mod.summary,
                "confidence": mod.confidence,
                "status": mod.status,
                "created_at": _dt(mod.created_at),
                "questions": [
                    {
                        "id": q.id,
                        "position": q.position,
                        "question": q.question,
                        "options": _maybe_json(q.options),
                        "answer": q.answer,
                        "explanation": q.explanation,
                        "skill": q.skill,
                    }
                    for q in sorted(mod.questions, key=lambda q: q.position)
                ],
            }
            for mod in modules
        ],
        "agent_usage": [
            {
                "id": r.id,
                "flow": r.flow,
                "step": r.step,
                "agent": r.agent,
                "status": r.status,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "created_at": _dt(r.created_at),
            }
            for r in runs
        ],
        "audit_trail": [
            {
                "id": e.id,
                "action": e.action,
                "target_type": e.target_type,
                "target_id": e.target_id,
                "detail": _maybe_json(e.detail),
                "created_at": _dt(e.created_at),
            }
            for e in audit_entries
        ],
    }


def erase_user(db: Session, user: User) -> dict[str, int]:
    """Delete ``user`` and their personal data; anonymize surviving records.

    Returns per-table deletion counts for the caller's confirmation message.
    Ordering respects FK relationships so this is safe on Postgres too.

    Deletion semantics for Studio and other RESTRICT dependents: every
    user-owned record is deleted explicitly before the rows it references
    (job events -> jobs -> projects -> modules/chat -> user), so no
    orphans remain and no foreign-key violation can leak a 500. Platform
    configuration rows that merely credit the user (prompt/policy versions,
    improvement decisions, content versions on surviving modules) are
    anonymized to NULL user references, mirroring agent runs / audit logs.
    Erasure is rejected with 409 while a Studio job is queued/running or a
    content-generation job is running, because a live worker could
    recreate user-owned rows mid-erasure. The whole erasure runs in one
    transaction: any integrity failure rolls back and surfaces as 409.
    """
    uid = user.id
    counts: dict[str, int] = {}

    active_studio_job = db.scalar(
        select(StudioJob.id)
        .where(StudioJob.owner_id == uid, StudioJob.active_key.isnot(None))
        .limit(1)
    )
    if active_studio_job is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot erase account while a Studio job is active",
        )
    active_content_job = db.scalar(
        select(ContentJob.id)
        .where(ContentJob.teacher_id == uid, ContentJob.status == "running")
        .limit(1)
    )
    if active_content_job is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot erase account while a content job is running",
        )

    try:
        # Keep an audit trail that the account was erased (no PII: id only).
        audit.record(
            db,
            actor_id=None,
            action="user.erased",
            target_type="user",
            target_id=uid,
            detail={"self_service": True},
            commit=False,
        )

        module_ids = list(
            db.scalars(select(ContentModule.id).where(ContentModule.created_by == uid)).all()
        )

        # --- AI Studio dependents (before modules/chat/users they reference) ---
        project_ids = list(
            db.scalars(select(StudioProject.id).where(StudioProject.owner_id == uid)).all()
        )
        job_conditions = [StudioJob.owner_id == uid]
        if project_ids:
            job_conditions.append(StudioJob.project_id.in_(project_ids))
        job_ids = list(db.scalars(select(StudioJob.id).where(or_(*job_conditions))).all())
        if job_ids:
            counts["studio_job_events"] = int(
                db.execute(
                    delete(StudioJobEvent).where(StudioJobEvent.job_id.in_(job_ids))
                ).rowcount
                or 0
            )
            counts["studio_jobs"] = int(
                db.execute(delete(StudioJob).where(StudioJob.id.in_(job_ids))).rowcount or 0
            )
        else:
            counts["studio_job_events"] = 0
            counts["studio_jobs"] = 0
        counts["studio_projects"] = int(
            db.execute(
                delete(StudioProject).where(StudioProject.owner_id == uid)
            ).rowcount
            or 0
        )

        # --- Assessment attempts (their module/version FKs are NOT NULL) ---
        # The user's own attempts anywhere, plus any learner's attempts on
        # the user's modules (those modules and versions are torn down below).
        assessment_conditions = [AssessmentAttempt.learner_id == uid]
        if module_ids:
            assessment_conditions.append(AssessmentAttempt.module_id.in_(module_ids))
        counts["assessment_attempts"] = int(
            db.execute(
                delete(AssessmentAttempt).where(or_(*assessment_conditions))
            ).rowcount
            or 0
        )

        # --- Remaining user-owned operational/personal rows ---
        counts["content_jobs"] = int(
            db.execute(delete(ContentJob).where(ContentJob.teacher_id == uid)).rowcount or 0
        )
        counts["chat_attachments"] = int(
            db.execute(
                delete(ChatAttachment).where(ChatAttachment.learner_id == uid)
            ).rowcount
            or 0
        )
        counts["feedback_events"] = int(
            db.execute(
                delete(FeedbackEvent).where(FeedbackEvent.learner_id == uid)
            ).rowcount
            or 0
        )

        # --- Content/classes authored by the user (tear down shared structures) ---
        question_ids = []
        if module_ids:
            question_ids = list(
                db.scalars(
                    select(ModuleQuestion.id).where(ModuleQuestion.module_id.in_(module_ids))
                ).all()
            )
            # Preserve other learners' answer history but drop references to removed content.
            if question_ids:
                db.execute(
                    update(Attempt)
                    .where(Attempt.module_question_id.in_(question_ids))
                    .values(module_question_id=None)
                )
            db.execute(
                update(Attempt).where(Attempt.module_id.in_(module_ids)).values(module_id=None)
            )
            db.execute(delete(Assignment).where(Assignment.module_id.in_(module_ids)))
            db.execute(delete(ModuleQuestion).where(ModuleQuestion.module_id.in_(module_ids)))
            counts["modules"] = int(
                db.execute(delete(ContentModule).where(ContentModule.id.in_(module_ids))).rowcount
                or 0
            )

        class_ids = list(
            db.scalars(select(Classroom.id).where(Classroom.teacher_id == uid)).all()
        )
        if class_ids:
            db.execute(delete(Enrollment).where(Enrollment.class_id.in_(class_ids)))
            db.execute(delete(Assignment).where(Assignment.class_id.in_(class_ids)))
            counts["classes"] = int(
                db.execute(delete(Classroom).where(Classroom.id.in_(class_ids))).rowcount or 0
            )

        # --- Learner-owned personal data ---
        counts["practice_questions"] = int(
            db.execute(delete(PracticeQuestion).where(PracticeQuestion.learner_id == uid)).rowcount
            or 0
        )
        counts["agent_memory"] = int(
            db.execute(
                delete(LearnerAgentMemory).where(LearnerAgentMemory.learner_id == uid)
            ).rowcount
            or 0
        )
        counts["agent_memories"] = int(
            db.execute(delete(AgentMemory).where(AgentMemory.learner_id == uid)).rowcount or 0
        )
        counts["skill_mastery"] = int(
            db.execute(delete(SkillMastery).where(SkillMastery.learner_id == uid)).rowcount or 0
        )
        counts["attempts"] = int(
            db.execute(delete(Attempt).where(Attempt.learner_id == uid)).rowcount or 0
        )
        counts["chat_messages"] = int(
            db.execute(delete(ChatHistory).where(ChatHistory.learner_id == uid)).rowcount or 0
        )
        counts["enrollments"] = int(
            db.execute(delete(Enrollment).where(Enrollment.learner_id == uid)).rowcount or 0
        )
        counts["assignments"] = int(
            db.execute(delete(Assignment).where(Assignment.assigned_by == uid)).rowcount or 0
        )

        # --- Anonymize records that must survive (no PII retained) ---
        counts["agent_runs_anonymized"] = int(
            db.execute(update(AgentRun).where(AgentRun.user_id == uid).values(user_id=None)).rowcount
            or 0
        )
        counts["audit_logs_anonymized"] = int(
            db.execute(update(AuditLog).where(AuditLog.actor_id == uid).values(actor_id=None)).rowcount
            or 0
        )
        counts["content_versions_anonymized"] = int(
            db.execute(
                update(ContentModuleVersion)
                .where(ContentModuleVersion.created_by == uid)
                .values(created_by=None)
            ).rowcount
            or 0
        )
        counts["prompt_versions_anonymized"] = int(
            db.execute(
                update(PromptVersion).where(PromptVersion.created_by == uid).values(created_by=None)
            ).rowcount
            or 0
        )
        counts["policy_versions_anonymized"] = int(
            db.execute(
                update(PolicyVersion).where(PolicyVersion.created_by == uid).values(created_by=None)
            ).rowcount
            or 0
        )
        counts["improvement_proposals_anonymized"] = int(
            db.execute(
                update(ImprovementProposal)
                .where(ImprovementProposal.decided_by == uid)
                .values(decided_by=None)
            ).rowcount
            or 0
        )

        counts["user"] = int(db.execute(delete(User).where(User.id == uid)).rowcount or 0)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account cannot be erased while related records are in use",
        ) from exc
    return counts
