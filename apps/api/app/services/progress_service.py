"""Progress, mastery and agent-memory service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.progress import Attempt, LearnerAgentMemory, SkillMastery
from app.schemas.progress import (
    AnalysisOut,
    AttemptOut,
    FocusSkillOut,
    MasteryOut,
    MissedAttemptOut,
    ProgressOut,
)
from app.services import memory_service

XP_PER_CORRECT = 10
MASTERY_STEP = 8

# Spaced-repetition bounds (SM-2 style).
EASE_MIN, EASE_MAX, EASE_DEFAULT = 1.3, 3.0, 2.5


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def schedule_review(
    mastery: SkillMastery, *, is_correct: bool, now: datetime | None = None
) -> None:
    """Update a mastery row's score *and* its review schedule, in place.

    Correct answers widen the interval (1 → 3 → interval × ease) and nudge ease
    up; a mistake resets the interval and lowers ease, so weak skills resurface
    sooner. This is what lets the agent ask "what is due today?".
    """
    now = now or _utcnow()
    # Column defaults apply on flush, not construction, so a fresh (detached) row
    # can still read back ``None`` here — normalise before doing arithmetic.
    interval_days = mastery.interval_days or 0
    ease = mastery.ease if mastery.ease is not None else EASE_DEFAULT
    score = mastery.score or 0

    if is_correct:
        mastery.score = min(100, score + MASTERY_STEP)
        if interval_days <= 0:
            interval = 1
        elif interval_days == 1:
            interval = 3
        else:
            interval = max(1, round(interval_days * ease))
        ease = min(EASE_MAX, round(ease + 0.1, 3))
    else:
        mastery.score = max(0, score - MASTERY_STEP)
        interval = 1
        ease = max(EASE_MIN, round(ease - 0.2, 3))

    mastery.ease = ease
    mastery.interval_days = interval
    mastery.last_practiced_at = now
    mastery.due_at = now + timedelta(days=interval)


def _get_or_create_mastery(db: Session, learner_id: int, skill: str) -> SkillMastery:
    row = db.scalar(
        select(SkillMastery).where(
            SkillMastery.learner_id == learner_id, SkillMastery.skill == skill
        )
    )
    if row is None:
        row = SkillMastery(
            learner_id=learner_id,
            skill=skill,
            score=0,
            attempts=0,
            correct=0,
            interval_days=0,
            ease=EASE_DEFAULT,
        )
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
    commit: bool = True,
) -> Attempt:
    """Record one server-graded attempt (+ mastery/memory side effects).

    ``commit=False`` (T2-B2 graded app attempts) flushes inside the caller's
    transaction instead of committing, so the attempt row and every mastery
    update commit or roll back together. Default preserves existing callers.
    """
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
        schedule_review(mastery, is_correct=is_correct)

    if not commit:
        db.flush()
        if skill and not is_correct:
            memory_service.add_memory(
                db,
                learner_id=learner_id,
                kind="error",
                content=f"Missed a {skill} question (answered {given_answer or 'nothing'!r}).",
                skill=skill,
                importance=2,
                source_ref=f"attempt:{attempt.id}",
                commit=False,
            )
        return attempt

    db.commit()
    db.refresh(attempt)

    # Capture the episode so the agent can revisit this skill later.
    if skill and not is_correct:
        memory_service.add_memory(
            db,
            learner_id=learner_id,
            kind="error",
            content=f"Missed a {skill} question (answered {given_answer or 'nothing'!r}).",
            skill=skill,
            importance=2,
            source_ref=f"attempt:{attempt.id}",
        )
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


# ---------------------------------------------------------------------------
# Agent review: deterministic failure summary + practice suggestions.
#
# Deliberately NOT an LLM call: it is instant, free and grounded in exactly the
# numbers the server graded, so the advice can never hallucinate a score.
# ---------------------------------------------------------------------------

# (keywords, how-to-improve tip). First keyword matched on the lower-cased skill
# name wins; unknown skills get a generic tip. Skills come from the content
# generator, so treat them as open vocabulary.
_SKILL_TIPS: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("word order", "word-order"),
        "English sentences follow Subject → Verb → Object. Rebuild short sentences "
        "from shuffled cards until the pattern feels automatic, then try longer ones.",
    ),
    (
        ("vocabulary", "word bank"),
        "Review new words on their review schedule and force yourself to use each "
        "one in your own sentence — recognition beats production until you write.",
    ),
    (
        ("tense", "past", "present", "future", "grammar"),
        "Pick one tense at a time and drill one affirmative, one negative and one "
        "question in it. Mixed-tense practice comes after the single form is solid.",
    ),
    (
        ("fill in the blank", "blank", "cloze"),
        "Read the whole sentence before answering and predict the missing word in "
        "your head first; context clues nearly always signal the answer.",
    ),
    (
        ("preposition",),
        "Learn prepositions as fixed chunks ('in the morning', 'good at') rather than "
        "translating word by word — they rarely follow logic.",
    ),
    (
        ("article", " a ", " the "),
        "Drill a/an/the against countability: specific 'the', first mention 'a/an', "
        "general plurals and uncountables often take nothing at all.",
    ),
    (
        ("reading",),
        "Work through short reading sets at your level and note the exact words you "
        "missed — guessing from context improves much faster with a narrow gap list.",
    ),
    (
        ("speaking", "pronunciation", "voice"),
        "Shadow short model sentences out loud: record yourself, compare, repeat. "
        "Ten minutes daily beats one long session a week.",
    ),
    (
        ("listening",),
        "Listen to one short clip twice — first for the gist, second for every word "
        "— then check which ones you misheard.",
    ),
    (
        ("question", "questions"),
        "Re-read any question you missed and say aloud *why* your answer was wrong; "
        "the pattern usually repeats within two or three questions.",
    ),
)
_GENERIC_TIP = (
    "Re-read the exact question you missed, write your corrected answer by hand, "
    "then try two fresh questions on the same skill."
)

FOCUS_SCORE_MAX = 70
FOCUS_SKILLS_LIMIT = 3
RECENT_MISS_LIMIT = 5
ANALYSIS_WINDOW = 50


def _tip_for(skill: str) -> str:
    """How-to-improve advice for a skill name produced by the content generator."""
    lowered = f" {skill.lower().strip()} "
    for keywords, tip in _SKILL_TIPS:
        for keyword in keywords:
            if keyword in lowered:
                return tip
    return _GENERIC_TIP


def build_analysis(db: Session, learner_id: int) -> AnalysisOut:
    """Summarise what the learner failed at and what to work on next."""
    progress = get_progress(db, learner_id)
    if progress.total_attempts == 0:
        return AnalysisOut()

    focus: list[FocusSkillOut] = []
    tracked = sorted(
        (item for item in progress.skills if item.attempts > 0),
        key=lambda item: (item.score, item.correct / item.attempts),
    )
    for item in tracked:
        if len(focus) >= FOCUS_SKILLS_LIMIT:
            break
        if item.score >= FOCUS_SCORE_MAX:
            break  # sorted by score, everything after is stronger
        focus.append(
            FocusSkillOut(
                skill=item.skill,
                score=item.score,
                correct=item.correct,
                attempts=item.attempts,
                tip=_tip_for(item.skill),
                practice_prompt=(
                    f"I keep missing {item.skill} questions "
                    f"({item.correct} of {item.attempts} correct). "
                    f"Give me a short, focused {item.skill} practice set at my level."
                ),
            )
        )

    misses = [
        MissedAttemptOut(
            id=attempt.id,
            skill=attempt.skill,
            given_answer=attempt.given_answer,
            created_at=attempt.created_at,
        )
        for attempt in list_attempts(db, learner_id, limit=ANALYSIS_WINDOW)
        if not attempt.is_correct
    ][:RECENT_MISS_LIMIT]

    weakest = focus[0] if focus else None
    summary_parts = [
        f"Across {progress.total_attempts} graded answers you were correct "
        f"{progress.accuracy}% of the time ({progress.correct_attempts} correct)."
    ]
    if weakest:
        summary_parts.append(
            f"Your weakest area right now is {weakest.skill} — {weakest.score}% mastery "
            f"({weakest.correct} of {weakest.attempts} answers correct), and {len(misses)} "
            f"of your recent misses are listed below. Keep working on that section; the "
            f"agent will resurface it on its review schedule."
        )
    else:
        summary_parts.append(
            "No weak area stands out — every tracked skill is above the mastery "
            "threshold. Add more modules to widen what is tracked."
        )

    return AnalysisOut(
        has_data=True,
        accuracy=progress.accuracy,
        total_attempts=progress.total_attempts,
        correct_attempts=progress.correct_attempts,
        summary=" ".join(summary_parts),
        focus_skills=focus,
        recent_misses=misses,
        next_best_prompt=(
            weakest.practice_prompt
            if weakest
            else "Give me a mixed practice set across all the skills I have tracked so far."
        ),
    )
