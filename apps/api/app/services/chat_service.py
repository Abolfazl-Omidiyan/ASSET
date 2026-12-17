"""Chat persistence service."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import commit_keep_state
from app.models.chat import ChatHistory
from app.models.chat_attachment import ChatAttachment
from app.models.practice import PracticeQuestion
from app.models.studio_project import StudioProject
from app.schemas.agent import LessonPlan
from app.schemas.chat import ChatMessageOut, SessionSummary

# Display kinds for rich bubbles. ``kind`` on the message hints at what produced
# it, and agent turns that generated an activity link a ``quiz_group`` so their
# interactive card can be rebuilt on history reload.
KIND_TEXT = "text"
KIND_QUIZ = "quiz"
KIND_GAME = "game"
KIND_IMAGE = "image"
KIND_PLAN = "lesson_plan"


def list_sessions(db: Session, learner_id: int) -> list[SessionSummary]:
    # AI Studio project conversations live in the same chat tables but are
    # owned by their project and managed at /ai-studio. Listing them here let
    # the Companion drawer open (and delete) Studio conversations, which is
    # exactly how Studio chats disappeared.
    studio_sessions = select(StudioProject.chat_session_id)
    session_ids = db.scalars(
        select(ChatHistory.session_id)
        .where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.session_id.not_in(studio_sessions),
        )
        .distinct()
    ).all()

    summaries: list[SessionSummary] = []
    for session_id in session_ids:
        first = db.scalar(
            select(ChatHistory)
            .where(
                ChatHistory.learner_id == learner_id,
                ChatHistory.session_id == session_id,
                ChatHistory.sender == "user",
            )
            .order_by(ChatHistory.created_at.asc())
        )
        title = _title_from_text(first.text) if first else "Learning Thread"
        summaries.append(SessionSummary(session_id=session_id, title=title))
    return summaries


def get_history(db: Session, learner_id: int, session_id: str) -> list[ChatMessageOut]:
    from app.services import quiz_service

    rows = db.scalars(
        select(ChatHistory)
        .where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.session_id == session_id,
        )
        .order_by(ChatHistory.created_at.asc())
    ).all()

    out: list[ChatMessageOut] = []
    for r in rows:
        attachments = db.scalars(
            select(ChatAttachment).where(ChatAttachment.message_id == r.id)
        ).all()
        att = [{"name": a.name, "mime": a.mime, "data": a.data} for a in attachments]
        quiz = None
        if r.sender == "agent" and r.quiz_group:
            group_rows = db.scalars(
                select(PracticeQuestion)
                .where(
                    PracticeQuestion.learner_id == learner_id,
                    PracticeQuestion.session_id == session_id,
                    PracticeQuestion.quiz_group == r.quiz_group,
                )
                .order_by(PracticeQuestion.position.asc())
            ).all()
            if group_rows:
                quiz = quiz_service.public_quiz(
                    r.quiz_title or "Interactive Practice",
                    "",
                    list(group_rows),
                    r.quiz_kind or "mcq",
                )
        plan = None
        if r.sender == "agent" and r.plan_json:
            try:
                plan = LessonPlan.model_validate_json(r.plan_json)
            except ValueError:
                plan = None  # a malformed stored plan still shows its text bubble
        out.append(
            ChatMessageOut(
                id=r.id,
                sender=("ai" if r.sender == "agent" else r.sender),
                text=r.text,
                created_at=r.created_at.isoformat() if r.created_at else None,
                kind=(r.kind or KIND_TEXT) if r.sender == "agent" else None,
                quiz=quiz,
                plan=plan,
                attachments=att,
            )
        )
    return out


def add_message(
    db: Session,
    learner_id: int,
    session_id: str,
    sender: str,
    text: str,
    *,
    kind: str | None = None,
    quiz_group: str | None = None,
    quiz_title: str | None = None,
    quiz_kind: str | None = None,
    plan_json: str | None = None,
    attachments: list[dict] | None = None,
    commit: bool = True,
) -> ChatHistory:
    sender = "agent" if sender in ("ai", "agent") else "user"
    message = ChatHistory(
        learner_id=learner_id,
        session_id=session_id,
        sender=sender,
        text=text,
        kind=kind,
        quiz_group=quiz_group,
        quiz_title=quiz_title,
        quiz_kind=quiz_kind,
        plan_json=plan_json,
    )
    db.add(message)
    if commit:
        # No refresh (and no post-commit expiry): both cost a SELECT per
        # message plus one for any later access to the request's user object.
        commit_keep_state(db)
    else:
        db.flush()
    if attachments:
        for a in attachments:
            db.add(ChatAttachment(
                message_id=message.id,
                learner_id=learner_id,
                name=a.get("name", "image"),
                mime=a.get("mime", "image/png"),
                data=a.get("data", ""),
            ))
        if commit:
            db.commit()
        else:
            db.flush()
    return message


def is_studio_session(db: Session, session_id: str) -> bool:
    """True when the session is owned by an AI Studio project."""
    return (
        db.scalar(
            select(StudioProject.id).where(StudioProject.chat_session_id == session_id)
        )
        is not None
    )


def reject_studio_session(db: Session, session_id: str) -> None:
    """Defense in depth for the Companion/Studio split.

    Studio conversations are read, written and deleted only through their
    project endpoints (which also own the jobs referencing their messages),
    never through the generic Companion chat API.
    """
    if is_studio_session(db, session_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This conversation belongs to an AI Studio project",
        )


def delete_session(db: Session, learner_id: int, session_id: str) -> bool:
    reject_studio_session(db, session_id)
    rows = db.scalars(
        select(ChatHistory).where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.session_id == session_id,
        )
    ).all()
    if not rows:
        return False
    ids = [r.id for r in rows]
    db.query(ChatAttachment).filter(ChatAttachment.message_id.in_(ids)).delete(synchronize_session=False)
    for r in rows:
        db.delete(r)
    db.commit()
    return True

def last_activity_kind(db: Session, learner_id: int) -> str | None:
    """The ``quiz_kind`` of the most recent generated activity, for variety.

    The planner uses this to avoid serving the same game shape twice in a row —
    the agent's memory of what it last produced is what makes the *next* choice
    feel deliberate.
    """
    row = db.scalar(
        select(ChatHistory)
        .where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.sender == "agent",
            ChatHistory.quiz_group.isnot(None),
        )
        .order_by(ChatHistory.created_at.desc())
    )
    return row.quiz_kind if row else None


def new_quiz_group() -> str:
    return uuid.uuid4().hex[:16]


def _title_from_text(text: str) -> str:
    import re
    t = text.strip()
    # strip attachment placeholders
    t = re.sub(r"\n\[Attached image:.*?\]", "", t).strip()
    words = [w for w in re.findall(r"[A-Za-z']+", t) if w.lower() not in {"hi", "hello", "hey", "thanks", "thank", "please"}]
    if not words:
        return "New conversation"
    title = " ".join(words[:6])
    return title[:40]


__all__ = [
    "KIND_TEXT",
    "KIND_QUIZ",
    "KIND_GAME",
    "KIND_IMAGE",
    "list_sessions",
    "get_history",
    "add_message",
    "recent_for_prompt",
    "last_activity_kind",
    "new_quiz_group",
]


def recent_for_prompt(
    db: Session, learner_id: int, session_id: str, limit: int
) -> list[dict[str, str]]:
    """The last ``limit`` turns of a session, oldest first, for the LLM prompt.

    Lesson-plan agent rows contribute their compacted document (not the
    one-line summary) so a follow-up like "give me the rest of the plan"
    continues the real plan instead of starting from a remembered title.
    """
    rows = db.scalars(
        select(ChatHistory)
        .where(
            ChatHistory.learner_id == learner_id,
            ChatHistory.session_id == session_id,
        )
        .order_by(ChatHistory.created_at.desc(), ChatHistory.id.desc())
        .limit(limit)
    ).all()
    turns: list[dict[str, str]] = []
    for r in reversed(rows):
        content = r.text
        if r.sender == "agent" and r.plan_json:
            try:
                content = compact_plan_text(
                    LessonPlan.model_validate_json(r.plan_json)
                )
            except ValueError:
                content = r.text
        # Long teacher turns (pasted student essays) are compacted for the
        # context block: the model just read the CURRENT essay in full — this
        # list only has to give later turns their gist, not a copy-bloat.
        if len(content) > 2400:
            content = content[:2400].rstrip() + " …"
        turns.append(
            {
                "role": "user" if r.sender == "user" else "assistant",
                "content": content or "",
            }
        )
    return turns


def compact_plan_text(plan: LessonPlan) -> str:
    """A compact plain-text rendering of a lesson plan for the model's context.

    Carries the whole structure so the model can extend or amend the plan,
    without the JSON noise.
    """
    parts: list[str] = [f"Lesson plan — {plan.title}"]
    if plan.level:
        parts.append(f"Level: {plan.level}")
    if plan.duration_minutes:
        parts.append(f"Duration: {plan.duration_minutes} minutes")
    if plan.objectives:
        parts.append("Objectives: " + "; ".join(plan.objectives))
    for s in plan.stages:
        stage = f"Stage {s.name}"
        if s.minutes:
            stage += f" ({s.minutes} min)"
        if s.interaction:
            stage += f" [{s.interaction}]"
        if s.teacher_action:
            stage += f": teacher — {s.teacher_action}"
        if s.learner_activity:
            stage += f"; students — {s.learner_activity}"
        parts.append(stage)
    if plan.board_plan:
        parts.append("Board plan: " + " | ".join(plan.board_plan))
    if plan.materials:
        parts.append("Materials: " + "; ".join(plan.materials))
    if plan.assessment:
        parts.append("Assessment: " + "; ".join(plan.assessment))
    return "\n".join(parts)
