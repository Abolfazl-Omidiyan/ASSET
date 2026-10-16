"""Tutor chat endpoints — persistence + agent turn."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.agents import orchestrator
from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.chat import ChatMessageIn, ChatMessageOut, SessionSummary, TutorReply
from app.services import chat_service, progress_service

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/sessions", response_model=list[SessionSummary])
def list_sessions(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[SessionSummary]:
    # Identity comes from the token — never from a client-supplied user id.
    return chat_service.list_sessions(db, current_user.id)


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageOut])
def get_messages(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ChatMessageOut]:
    return chat_service.get_history(db, current_user.id, session_id)


@router.post("/messages", response_model=TutorReply)
def send_message(
    payload: ChatMessageIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TutorReply:
    """Persist the user's turn, run the tutor agent, persist and return the reply."""
    chat_service.add_message(db, current_user.id, payload.session_id, "user", payload.text)

    memory = progress_service.get_memory(db, current_user.id)
    memory_context = None
    if memory:
        parts = [p for p in (memory.weakness_identified, memory.successful_strategy) if p]
        memory_context = " | ".join(parts) or None

    agent_payload = orchestrator.tutor_turn(
        prompt=payload.text,
        level=current_user.level,
        name=current_user.name,
        goals=current_user.goals,
        interests=current_user.interests,
        memory_context=memory_context,
    )

    chat_service.add_message(db, current_user.id, payload.session_id, "agent", agent_payload.text_response)

    quiz = agent_payload if agent_payload.questions else None
    return TutorReply(text=agent_payload.text_response, quiz=quiz, meta={"model": settings.ai_model_name})


@router.get("/_limits")
def limits() -> dict[str, int]:
    """Expose configured guardrail limits for the client."""
    return {"max_prompt_len": settings.max_prompt_len, "max_chat_history": settings.max_chat_history}
