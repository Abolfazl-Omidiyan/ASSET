"""Formal assessment attempts.

An attempt is pinned to the published content version at creation time. The
answer key stays in that private version; this module grades server-side and
never copies expected answers into an attempt result.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.assessment_attempt import AssessmentAttempt
from app.models.content import ContentModule
from app.models.content_version import ContentModuleVersion


class AttemptNotFound(ValueError):
    """The attempt does not exist or belongs to another learner."""


class StalePublishedVersion(ValueError):
    """The version the learner displayed is no longer the published one."""


class InvalidSubmission(ValueError):
    """The submitted answer list is structurally invalid."""


def _load_artifact(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        artifact = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return artifact if isinstance(artifact, dict) else {}


def _questions(artifact: dict) -> list[dict]:
    atype = artifact.get("type")
    questions: list[Any] = []
    if atype == "quiz":
        questions = list(artifact.get("questions") or [])
    elif atype == "exam":
        for section in artifact.get("sections") or []:
            if isinstance(section, dict):
                questions.extend(section.get("questions") or [])
    return [question for question in questions if isinstance(question, dict)]


def start_attempt(
    db: Session,
    token: str,
    learner_id: int,
    published_version_id: int,
) -> AssessmentAttempt:
    module = db.query(ContentModule).filter(ContentModule.share_token == token).first()
    if module is None or module.status != "published" or not module.published_version_id:
        raise ValueError("Activity not available")
    if module.published_version_id != published_version_id:
        raise StalePublishedVersion("Assessment version is no longer available")
    version = db.get(ContentModuleVersion, published_version_id)
    if version is None or version.module_id != module.id:
        raise ValueError("Invalid published version")
    artifact = _load_artifact(version.artifact_json)
    if artifact.get("type") not in ("quiz", "exam"):
        raise ValueError("Unsupported assessment type")
    attempt = AssessmentAttempt(
        learner_id=learner_id,
        module_id=module.id,
        published_version_id=published_version_id,
        status="started",
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    return attempt


def _claim_attempt(
    db: Session, attempt_id: int, learner_id: int
) -> tuple[AssessmentAttempt, bool]:
    """Atomically move a started attempt into grading.

    Returns ``(attempt, claimed)``. The first request wins; concurrent or
    repeated requests observe the stored attempt instead of regrading it. The
    conditional UPDATE is the first statement so two submissions cannot both
    read ``started`` and then overwrite each other.
    """
    claimed = db.execute(
        update(AssessmentAttempt)
        .where(
            AssessmentAttempt.id == attempt_id,
            AssessmentAttempt.learner_id == learner_id,
            AssessmentAttempt.status == "started",
        )
        .values(status="grading")
    )
    if claimed.rowcount == 1:
        attempt = db.get(AssessmentAttempt, attempt_id)
        if attempt is None:  # pragma: no cover - row just updated
            raise AttemptNotFound("Attempt not found")
        return attempt, True

    attempt = db.get(AssessmentAttempt, attempt_id)
    if attempt is None or attempt.learner_id != learner_id:
        raise AttemptNotFound("Attempt not found")
    db.refresh(attempt)
    return attempt, False


def submit_attempt(
    db: Session, attempt_id: int, learner_id: int, answers: list[dict]
) -> AssessmentAttempt:
    attempt, claimed = _claim_attempt(db, attempt_id, learner_id)
    if not claimed:
        # Idempotent replay: a completed attempt returns its original result and
        # can never be regraded with a different answer set.
        return attempt

    try:
        version = db.get(ContentModuleVersion, attempt.published_version_id)
        if version is None or version.module_id != attempt.module_id:
            raise ValueError("Assessment version unavailable")
        artifact = _load_artifact(version.artifact_json)
        questions = _questions(artifact)
        by_id = {str(question.get("id")): question for question in questions}

        if not isinstance(answers, list):
            raise InvalidSubmission("Invalid answers")

        results: list[dict[str, Any]] = []
        normalized_answers: list[dict[str, str]] = []
        seen: set[str] = set()
        correct_count = 0
        total = 0

        for submitted in answers:
            if not isinstance(submitted, dict):
                raise InvalidSubmission("Invalid answer")
            raw_question_id = submitted.get("question_id")
            if raw_question_id is None:
                raise ValueError("Invalid answer")
            question_id = str(raw_question_id)
            if question_id in seen:
                raise ValueError(f"Duplicate question {question_id}")
            question = by_id.get(question_id)
            if question is None:
                raise ValueError(f"Unknown question {question_id}")
            seen.add(question_id)

            raw_answer = submitted.get("answer")
            given = "" if raw_answer is None else str(raw_answer)
            expected = str(question.get("answer", "")).strip().lower()
            is_correct = bool(expected) and given.strip().lower() == expected
            if is_correct:
                correct_count += 1
            total += 1
            normalized_answers.append({"question_id": question_id, "answer": given})
            results.append(
                {"question_id": question_id, "given": given, "correct": is_correct}
            )

        score = (correct_count / total) if total else 0.0
        attempt.answers_json = json.dumps(normalized_answers)
        attempt.result_json = json.dumps(
            {
                "score": score,
                "correct": correct_count,
                "total": total,
                "results": results,
            }
        )
        attempt.score = score
        attempt.status = "graded"
        attempt.submitted_at = datetime.now(UTC)
        db.commit()
    except Exception:
        # Release the claim so a rejected submission leaves the attempt usable.
        db.rollback()
        raise

    db.refresh(attempt)
    return attempt


def get_attempt(db: Session, attempt_id: int, learner_id: int) -> AssessmentAttempt:
    attempt = db.get(AssessmentAttempt, attempt_id)
    if attempt is None or attempt.learner_id != learner_id:
        raise AttemptNotFound("Attempt not found")
    return attempt
