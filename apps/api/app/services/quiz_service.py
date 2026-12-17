"""Server-side quiz persistence + grading.

This is the heart of Phase 4's grading fix: the answer key never leaves the
server. Chat quizzes are stored as :class:`PracticeQuestion` rows; published
module questions already live in ``module_questions``. Both are graded here and
feed mastery, agent memory and adaptive difficulty.
"""

from __future__ import annotations

import json
import logging

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.agents.judge import judge_word_order
from app.models.content import ContentModule, ModuleQuestion
from app.models.content_version import ContentModuleVersion
from app.models.practice import PracticeQuestion
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.schemas.progress import MasteryOut
from app.schemas.quiz import GradeResult, PublicQuestion, PublicQuiz
from app.services import adaptive, progress_service, publication_snapshot
from app.services.grading import (
    answers_match,
    is_word_order_attempt,
    same_word_order,
    sentence_tokens,
)

logger = logging.getLogger("asset.quiz")


# --- Persistence -------------------------------------------------------------

def persist_practice_questions(
    db: Session,
    *,
    learner_id: int,
    session_id: str,
    payload: AgentPayload,
    quiz_group: str | None = None,
) -> list[PracticeQuestion]:
    """Store an on-the-fly chat quiz so it can be graded server-side.

    ``quiz_group`` ties the rows to the chat message that introduced them, so
    history reloads can rebuild the interactive card.

    Generated questions are untrusted model output: entries without a real
    question or answer are dropped (and logged) instead of being persisted
    and presented to the learner as a working quiz.
    """
    valid = [
        q
        for q in payload.questions
        if str(q.question or "").strip() and str(q.answer or "").strip()
    ]
    if len(valid) != len(payload.questions):
        logger.warning(
            "dropped %s malformed generated question(s) before persistence",
            len(payload.questions) - len(valid),
        )
    stored: list[PracticeQuestion] = []
    for idx, question in enumerate(valid):
        row = PracticeQuestion(
            learner_id=learner_id,
            session_id=session_id,
            position=idx,
            skill=question.skill,
            question=question.question,
            options=json.dumps(question.options),
            answer=question.answer,
            explanation=question.explanation,
            quiz_group=quiz_group,
        )
        db.add(row)
        stored.append(row)
    if stored:
        db.commit()
        for row in stored:
            db.refresh(row)
    return stored


def public_quiz(
    title: str, description: str, questions: list[PracticeQuestion], kind: str = "mcq"
) -> PublicQuiz:
    return PublicQuiz(
        title=title or "Interactive Practice",
        description=description or "",
        kind=kind,
        questions=[
            PublicQuestion(
                id=q.id,
                question=q.question,
                options=json.loads(q.options) if q.options else [],
                skill=q.skill,
                position=q.position,
                source="practice",
            )
            for q in sorted(questions, key=lambda q: q.position)
        ],
    )


# --- Grading -----------------------------------------------------------------

def _mastery_for(progress, skill: str | None) -> MasteryOut | None:
    if not skill:
        return None
    return next((s for s in progress.skills if s.skill == skill), None)


def _grade(selected: str, answer: str) -> tuple[bool, bool]:
    """Grade one answer, returning ``(is_correct, accepted_alternative)``.

    Exact match first (free). Punctuation-insensitive but same-order matches are
    also free — a word-order sentence assembled without its final full stop is
    still the right sentence. Only a genuine reordering reaches the adjudicator,
    because multiple valid orders are common in word-order exercises and that is
    what keeps correct sentences from grading as wrong.
    """
    if answers_match(selected, answer) or same_word_order(selected, answer):
        return True, False
    if is_word_order_attempt(selected, answer):
        accepted, _reason = judge_word_order(
            sentence=selected, reference=answer, tokens=sentence_tokens(answer)
        )
        if accepted:
            return True, True
    return False, False


def _finalize(
    db: Session,
    learner: User,
    *,
    is_correct: bool,
    skill: str | None,
    given_answer: str,
    session_id: str | None = None,
    module_id: int | None = None,
    module_question_id: int | None = None,
) -> GradeResult:
    progress_service.record_attempt(
        db,
        learner_id=learner.id,
        is_correct=is_correct,
        skill=skill,
        given_answer=given_answer,
        session_id=session_id,
        module_id=module_id,
        module_question_id=module_question_id,
    )

    # Long-term agent memory: remember what helps and what hurts. Teachers are not
    # learners — recording "Needs work on Word order" against a teacher's profile
    # is what made the tutor treat a teacher account like a student.
    is_learner = getattr(learner, "role", "learner") == "learner"
    if skill and is_learner:
        if is_correct:
            progress_service.upsert_memory(
                db, learner_id=learner.id, strategy=f"Responds well to {skill} practice"
            )
        else:
            progress_service.upsert_memory(
                db, learner_id=learner.id, weakness=f"Needs work on {skill}"
            )

    progress = progress_service.get_progress(db, learner.id)

    # Let performance move the level, unless the learner pinned it themselves or
    # this account is not a learner at all.
    changed = False
    if is_learner and not getattr(learner, "level_locked", False):
        new_level, changed = adaptive.evaluate_level_change(
            current_level=learner.level,
            total_attempts=progress.total_attempts,
            accuracy=progress.accuracy,
        )
        if changed:
            learner.level = new_level
            db.commit()

    return GradeResult(
        question_id=0,
        source="practice",
        is_correct=is_correct,
        correct_answer="",
        explanation=None,
        skill=skill,
        mastery=_mastery_for(progress, skill),
        level=learner.level,
        level_changed=changed,
        xp_awarded=progress_service.XP_PER_CORRECT if is_correct else 0,
    )


def grade_practice(
    db: Session, learner: User, *, question_id: int, selected: str
) -> GradeResult:
    question = db.get(PracticeQuestion, question_id)
    if question is None or question.learner_id != learner.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found")

    is_correct, accepted_alternative = _grade(selected, question.answer)
    skill = question.skill or "General"
    result = _finalize(
        db,
        learner,
        is_correct=is_correct,
        skill=skill,
        given_answer=selected,
        session_id=question.session_id,
    )
    return result.model_copy(
        update={
            "question_id": question.id,
            "source": "practice",
            "correct_answer": question.answer,
            "accepted_alternative": accepted_alternative,
            "explanation": question.explanation,
        }
    )


def grade_module(
    db: Session,
    learner: User,
    *,
    question_id: int,
    selected: str,
    published_version_id: int,
) -> GradeResult:
    question = db.get(ModuleQuestion, question_id)
    if question is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Question not found"
        )

    module = db.get(ContentModule, question.module_id)
    if module is None or module.status != "published":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Question is not available for practice",
        )

    # Grade the version the learner displayed, never a newer draft. The
    # published pointer is the only version a client may name.
    if module.published_version_id != published_version_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published version has changed",
        )
    version = db.get(ContentModuleVersion, published_version_id)
    if version is None or version.module_id != module.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published version is unavailable",
        )
    snapshot = publication_snapshot.load_snapshot(version)
    if snapshot is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published version is unavailable",
        )
    published_question = next(
        (row for row in snapshot.questions if row.id == question.id), None
    )
    if published_question is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Question not found"
        )

    is_correct, accepted_alternative = _grade(
        selected, published_question.answer
    )
    skill = (
        published_question.skill
        or snapshot.topic
        or snapshot.module_type.title()
    )
    result = _finalize(
        db,
        learner,
        is_correct=is_correct,
        skill=skill,
        given_answer=selected,
        module_id=module.id,
        module_question_id=question.id,
    )
    # Module practice is learner-facing: correctness and progress are safe, but
    # the stored answer key and explanation must never leave the server. (Chat
    # practice keeps its post-answer feedback because the question belongs to
    # that learner's own session.)
    return result.model_copy(
        update={
            "question_id": question.id,
            "source": "module",
            "correct_answer": "",
            "accepted_alternative": accepted_alternative,
            "explanation": None,
        }
    )
