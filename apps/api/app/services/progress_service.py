"""Progress, mastery and agent-memory service."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.progress import Attempt, LearnerAgentMemory, SkillMastery
from app.schemas.progress import AttemptOut, MasteryOut, ProgressOut

XP_PER_CORRECT = 10
MASTERY_STEP = 8


def _get_or_create_mastery(db: Session, learner_id: int, skill: str) -> SkillMastery:
    row = db.scalar(
        select(SkillMastery).where(
            SkillMastery.learner_id == learner_id, SkillMastery.skill == skill
        )
    )
    if row is None:
        row = SkillMastery(learner_id=learner_id, skill=skill, score=0, attempts=0, correct=0)
        db.add(row)
        db.flush()
    return row


def record_attempt(
    db: Session,
    *,
    learner_id: int,
    is_correct: bool,
    skill: str | None = None,
    given_answer: str | None = None,
    session_id: str | None = None,
    module_id: int | None = None,
    module_question_id: int | None = None,
) -> Attempt:
    attempt = Attempt(
        learner_id=learner_id,
        session_id=session_id,
        module_id=module_id,
        module_question_id=module_question_id,
        skill=skill,
        given_answer=given_answer,
        is_correct=is_correct,
    )
    db.add(attempt)

    if skill:
        mastery = _get_or_create_mastery(db, learner_id, skill)
        mastery.attempts += 1
        if is_correct:
            mastery.correct += 1
            mastery.score = min(100, mastery.score + MASTERY_STEP)
        else:
            mastery.score = max(0, mastery.score - MASTERY_STEP)

    db.commit()
    db.refresh(attempt)
    return attempt


def upsert_memory(
    db: Session,
    *,
    learner_id: int,
    weakness: str | None = None,
    strategy: str | None = None,
) -> LearnerAgentMemory:
    memory = db.scalar(
        select(LearnerAgentMemory).where(LearnerAgentMemory.learner_id == learner_id)
    )
    if memory is None:
        memory = LearnerAgentMemory(
            learner_id=learner_id,
            weakness_identified=weakness,
            successful_strategy=strategy,
            interaction_count=1,
        )
        db.add(memory)
    else:
        if weakness:
            memory.weakness_identified = weakness
        if strategy:
            memory.successful_strategy = strategy
        memory.interaction_count += 1
    db.commit()
    db.refresh(memory)
    return memory


def get_memory(db: Session, learner_id: int) -> LearnerAgentMemory | None:
    return db.scalar(
        select(LearnerAgentMemory).where(LearnerAgentMemory.learner_id == learner_id)
    )


def _current_streak(db: Session, learner_id: int) -> int:
    rows = db.scalars(
        select(Attempt.is_correct)
        .where(Attempt.learner_id == learner_id)
        .order_by(Attempt.created_at.desc())
    ).all()
    streak = 0
    for is_correct in rows:
        if is_correct:
            streak += 1
        else:
            break
    return streak


def get_progress(db: Session, learner_id: int) -> ProgressOut:
    total = db.scalar(
        select(func.count()).select_from(Attempt).where(Attempt.learner_id == learner_id)
    ) or 0
    correct = db.scalar(
        select(func.count())
        .select_from(Attempt)
        .where(Attempt.learner_id == learner_id, Attempt.is_correct.is_(True))
    ) or 0
    accuracy = int(round((correct / total) * 100)) if total else 0

    skills = db.scalars(
        select(SkillMastery)
        .where(SkillMastery.learner_id == learner_id)
        .order_by(SkillMastery.skill.asc())
    ).all()

    return ProgressOut(
        total_attempts=total,
        correct_attempts=correct,
        accuracy=accuracy,
        streak=_current_streak(db, learner_id),
        xp=correct * XP_PER_CORRECT,
        skills=[MasteryOut.model_validate(s) for s in skills],
    )


def list_attempts(db: Session, learner_id: int, limit: int = 50) -> list[AttemptOut]:
    rows = db.scalars(
        select(Attempt)
        .where(Attempt.learner_id == learner_id)
        .order_by(Attempt.created_at.desc())
        .limit(limit)
    ).all()
    return [AttemptOut.model_validate(r) for r in rows]
