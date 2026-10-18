"""Classroom service: classes, enrollment, assignments and class analytics."""

from __future__ import annotations

import secrets
import string
from collections import defaultdict
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.classroom import Assignment, Classroom, Enrollment
from app.models.content import ContentModule, ModuleQuestion
from app.models.progress import Attempt, SkillMastery
from app.models.user import User
from app.schemas.classroom import (
    AssignmentForStudent,
    AssignmentOut,
    AtRiskStudent,
    ClassAnalytics,
    ClassOut,
    ItemDifficulty,
    RosterEntry,
    SkillStat,
)

_ALPHABET = string.ascii_uppercase + string.digits
AT_RISK_ACCURACY = 50
AT_RISK_MIN_ATTEMPTS = 3


# --- helpers -----------------------------------------------------------------

def _new_join_code(db: Session) -> str:
    for _ in range(12):
        code = "".join(secrets.choice(_ALPHABET) for _ in range(6))
        if db.scalar(select(Classroom.id).where(Classroom.join_code == code)) is None:
            return code
    raise HTTPException(status_code=500, detail="Could not allocate a class code")


def _counts(db: Session, class_id: int) -> tuple[int, int]:
    learners = db.scalar(
        select(func.count()).select_from(Enrollment).where(Enrollment.class_id == class_id)
    ) or 0
    assignments = db.scalar(
        select(func.count()).select_from(Assignment).where(Assignment.class_id == class_id)
    ) or 0
    return learners, assignments


def _serialize_class(db: Session, classroom: Classroom) -> ClassOut:
    learners, assignments = _counts(db, classroom.id)
    return ClassOut(
        id=classroom.id,
        name=classroom.name,
        description=classroom.description,
        join_code=classroom.join_code,
        teacher_id=classroom.teacher_id,
        created_at=classroom.created_at,
        learner_count=learners,
        assignment_count=assignments,
    )


def _require_owner(db: Session, class_id: int, user: User) -> Classroom:
    classroom = db.get(Classroom, class_id)
    if classroom is None:
        raise HTTPException(status_code=404, detail="Class not found")
    if classroom.teacher_id != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="You do not own this class")
    return classroom


def _question_count(db: Session, module_id: int) -> int:
    return db.scalar(
        select(func.count()).select_from(ModuleQuestion).where(ModuleQuestion.module_id == module_id)
    ) or 0


def attempts_summary(db: Session, learner_id: int, module_id: int) -> tuple[int, int, int]:
    """Return ``(attempts, correct, distinct_questions_attempted)`` for a module."""
    rows = db.scalars(
        select(Attempt).where(Attempt.learner_id == learner_id, Attempt.module_id == module_id)
    ).all()
    attempts = len(rows)
    correct = sum(1 for r in rows if r.is_correct)
    distinct = len({r.module_question_id for r in rows if r.module_question_id is not None})
    return attempts, correct, distinct


# --- classes -----------------------------------------------------------------

def create_class(db: Session, teacher: User, name: str, description: str | None) -> ClassOut:
    classroom = Classroom(
        name=name.strip(),
        description=(description or "").strip() or None,
        join_code=_new_join_code(db),
        teacher_id=teacher.id,
    )
    db.add(classroom)
    db.commit()
    db.refresh(classroom)
    return _serialize_class(db, classroom)


def list_classes(db: Session, teacher: User) -> list[ClassOut]:
    stmt = select(Classroom).order_by(Classroom.created_at.desc())
    if teacher.role != "admin":
        stmt = stmt.where(Classroom.teacher_id == teacher.id)
    return [_serialize_class(db, c) for c in db.scalars(stmt).all()]


def get_class(db: Session, class_id: int, user: User) -> ClassOut:
    return _serialize_class(db, _require_owner(db, class_id, user))


def join_class(db: Session, learner: User, join_code: str) -> ClassOut:
    code = join_code.strip().upper()
    classroom = db.scalar(select(Classroom).where(Classroom.join_code == code))
    if classroom is None:
        raise HTTPException(status_code=404, detail="No class found for that code")

    existing = db.scalar(
        select(Enrollment).where(
            Enrollment.class_id == classroom.id, Enrollment.learner_id == learner.id
        )
    )
    if existing is None:
        db.add(Enrollment(class_id=classroom.id, learner_id=learner.id))
        db.commit()
    return _serialize_class(db, classroom)


def list_my_classes(db: Session, learner: User) -> list[ClassOut]:
    class_ids = db.scalars(
        select(Enrollment.class_id).where(Enrollment.learner_id == learner.id)
    ).all()
    if not class_ids:
        return []
    rows = db.scalars(select(Classroom).where(Classroom.id.in_(class_ids))).all()
    return [_serialize_class(db, c) for c in rows]


# --- assignments -------------------------------------------------------------

def assign_module(
    db: Session,
    teacher: User,
    *,
    class_id: int,
    module_id: int,
    due_at: datetime | None,
) -> AssignmentOut:
    classroom = _require_owner(db, class_id, teacher)

    module = db.get(ContentModule, module_id)
    if module is None:
        raise HTTPException(status_code=404, detail="Module not found")
    if module.status != "published":
        raise HTTPException(status_code=400, detail="Only published modules can be assigned")

    assignment = db.scalar(
        select(Assignment).where(
            Assignment.class_id == classroom.id, Assignment.module_id == module_id
        )
    )
    if assignment is None:
        assignment = Assignment(
            class_id=classroom.id,
            module_id=module_id,
            assigned_by=teacher.id,
            due_at=due_at,
            status="active",
        )
        db.add(assignment)
    else:
        assignment.status = "active"
        assignment.due_at = due_at
    db.commit()
    db.refresh(assignment)
    return _serialize_assignment(db, assignment, classroom)


def _serialize_assignment(db: Session, assignment: Assignment, classroom: Classroom) -> AssignmentOut:
    module = db.get(ContentModule, assignment.module_id)
    learner_count, _ = _counts(db, classroom.id)
    question_count = _question_count(db, assignment.module_id)

    completed = 0
    if learner_count:
        learner_ids = db.scalars(
            select(Enrollment.learner_id).where(Enrollment.class_id == classroom.id)
        ).all()
        for learner_id in learner_ids:
            _, _, distinct = attempts_summary(db, learner_id, assignment.module_id)
            if question_count and distinct >= question_count:
                completed += 1

    return AssignmentOut(
        id=assignment.id,
        class_id=classroom.id,
        class_name=classroom.name,
        module_id=assignment.module_id,
        module_title=module.title if module else "(deleted module)",
        module_type=module.module_type if module else "lesson",
        level=module.level if module else "Intermediate",
        due_at=assignment.due_at,
        status=assignment.status,
        created_at=assignment.created_at,
        question_count=question_count,
        learner_count=learner_count,
        completion_rate=int(round(completed / learner_count * 100)) if learner_count else 0,
    )


def list_class_assignments(db: Session, class_id: int, teacher: User) -> list[AssignmentOut]:
    classroom = _require_owner(db, class_id, teacher)
    rows = db.scalars(
        select(Assignment)
        .where(Assignment.class_id == class_id)
        .order_by(Assignment.created_at.desc())
    ).all()
    return [_serialize_assignment(db, a, classroom) for a in rows]


def list_student_assignments(db: Session, learner: User) -> list[AssignmentForStudent]:
    class_ids = db.scalars(
        select(Enrollment.class_id).where(Enrollment.learner_id == learner.id)
    ).all()
    if not class_ids:
        return []

    classrooms = {c.id: c for c in db.scalars(select(Classroom).where(Classroom.id.in_(class_ids))).all()}
    assignments = db.scalars(
        select(Assignment)
        .where(Assignment.class_id.in_(class_ids), Assignment.status == "active")
        .order_by(Assignment.created_at.desc())
    ).all()

    out: list[AssignmentForStudent] = []
    for assignment in assignments:
        module = db.get(ContentModule, assignment.module_id)
        if module is None or module.status != "published":
            continue
        question_count = _question_count(db, assignment.module_id)
        attempts, correct, distinct = attempts_summary(db, learner.id, assignment.module_id)
        out.append(
            AssignmentForStudent(
                id=assignment.id,
                class_id=assignment.class_id,
                class_name=classrooms[assignment.class_id].name
                if assignment.class_id in classrooms
                else "",
                module_id=assignment.module_id,
                module_title=module.title,
                module_type=module.module_type,
                level=module.level,
                due_at=assignment.due_at,
                status=assignment.status,
                question_count=question_count,
                attempts=attempts,
                correct=correct,
                accuracy=int(round(correct / attempts * 100)) if attempts else 0,
                completed=bool(question_count) and distinct >= question_count,
            )
        )
    return out


# --- analytics ---------------------------------------------------------------

def class_analytics(db: Session, teacher: User, class_id: int) -> ClassAnalytics:
    classroom = _require_owner(db, class_id, teacher)

    learner_ids = sorted(
        db.scalars(select(Enrollment.learner_id).where(Enrollment.class_id == class_id)).all()
    )
    assignments = db.scalars(
        select(Assignment).where(Assignment.class_id == class_id)
    ).all()
    module_ids = [a.module_id for a in assignments]

    # Attempts across this class' learners + assigned modules.
    attempts: list[Attempt] = []
    if learner_ids and module_ids:
        attempts = list(
            db.scalars(
                select(Attempt).where(
                    Attempt.learner_id.in_(learner_ids), Attempt.module_id.in_(module_ids)
                )
            ).all()
        )
    total_attempts = len(attempts)
    correct_total = sum(1 for a in attempts if a.is_correct)
    avg_accuracy = int(round(correct_total / total_attempts * 100)) if total_attempts else 0

    # Completion: (learner, assignment) pairs where all questions were attempted.
    pairs = 0
    completed = 0
    if learner_ids:
        for assignment in assignments:
            question_count = _question_count(db, assignment.module_id)
            for learner_id in learner_ids:
                pairs += 1
                if question_count:
                    _, _, distinct = attempts_summary(db, learner_id, assignment.module_id)
                    if distinct >= question_count:
                        completed += 1
    completion_rate = int(round(completed / pairs * 100)) if pairs else 0

    # Skill stats from the shared mastery table.
    skills: list[SkillStat] = []
    at_risk: list[AtRiskStudent] = []
    roster: list[RosterEntry] = []
    if learner_ids:
        mastery_rows = db.scalars(
            select(SkillMastery).where(SkillMastery.learner_id.in_(learner_ids))
        ).all()
        per_skill: dict[str, list[SkillMastery]] = defaultdict(list)
        per_learner: dict[int, list[SkillMastery]] = defaultdict(list)
        for row in mastery_rows:
            per_skill[row.skill].append(row)
            per_learner[row.learner_id].append(row)
        for skill, rows in per_skill.items():
            skills.append(
                SkillStat(
                    skill=skill,
                    learners=len({r.learner_id for r in rows}),
                    avg_score=int(round(sum(r.score for r in rows) / len(rows))),
                    attempts=sum(r.attempts for r in rows),
                )
            )
        skills.sort(key=lambda s: (-s.attempts, s.skill))

        users = {
            u.id: u
            for u in db.scalars(select(User).where(User.id.in_(learner_ids))).all()
        }
        for learner_id in learner_ids:
            learner_attempts = [a for a in attempts if a.learner_id == learner_id]
            n = len(learner_attempts)
            c = sum(1 for a in learner_attempts if a.is_correct)
            acc = int(round(c / n * 100)) if n else 0
            user = users.get(learner_id)
            roster.append(
                RosterEntry(
                    learner_id=learner_id,
                    name=user.name if user else f"Learner {learner_id}",
                    email=user.email if user else "",
                    level=user.level if user else "Beginner",
                    attempts=n,
                    correct=c,
                    accuracy=acc,
                )
            )
            if n >= AT_RISK_MIN_ATTEMPTS and acc < AT_RISK_ACCURACY:
                rows = per_learner.get(learner_id, [])
                # Lowest score wins; equal scores go to the skill with the most
                # practice (more evidence of struggle) so the answer is the same
                # on SQLite and Postgres, where row order is not guaranteed.
                weakest = (
                    min(rows, key=lambda r: (r.score, -r.attempts)).skill if rows else None
                )
                at_risk.append(
                    AtRiskStudent(
                        learner_id=learner_id,
                        name=user.name if user else f"Learner {learner_id}",
                        attempts=n,
                        accuracy=acc,
                        weakest_skill=weakest,
                    )
                )
        at_risk.sort(key=lambda s: (s.accuracy, s.learner_id))

    # Hardest items: lowest accuracy first across assigned modules.
    hardest: list[ItemDifficulty] = []
    if module_ids:
        questions = db.scalars(
            select(ModuleQuestion).where(ModuleQuestion.module_id.in_(module_ids))
        ).all()
        module_titles = {
            m.id: m.title
            for m in db.scalars(select(ContentModule).where(ContentModule.id.in_(module_ids))).all()
        }
        tries_by_q: dict[int, list[int]] = defaultdict(list)
        for attempt in attempts:
            if attempt.module_question_id is not None:
                tries_by_q[attempt.module_question_id].append(1 if attempt.is_correct else 0)
        for question in questions:
            tries = tries_by_q.get(question.id)
            if not tries:
                continue
            correct = sum(tries)
            hardest.append(
                ItemDifficulty(
                    question_id=question.id,
                    module_id=question.module_id,
                    module_title=module_titles.get(question.module_id, ""),
                    question=question.question,
                    skill=question.skill,
                    attempts=len(tries),
                    correct=correct,
                    accuracy=int(round(correct / len(tries) * 100)),
                )
            )
        hardest.sort(key=lambda i: (i.accuracy, -i.attempts, i.question_id))
        hardest = hardest[:8]

    return ClassAnalytics(
        class_id=classroom.id,
        name=classroom.name,
        learner_count=len(learner_ids),
        assignment_count=len(assignments),
        total_attempts=total_attempts,
        avg_accuracy=avg_accuracy,
        completion_rate=completion_rate,
        skills=skills,
        hardest_items=hardest,
        at_risk=at_risk,
        roster=sorted(roster, key=lambda r: r.name.lower()),
    )
