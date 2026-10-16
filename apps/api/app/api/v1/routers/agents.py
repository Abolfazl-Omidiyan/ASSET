"""Stateless agent endpoints (tutor generation)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agents import moderation, orchestrator
from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.agent import GenerateRequest, GenerateResponse
from app.services import observability, quiz_service

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/generate", response_model=GenerateResponse)
def generate(
    payload: GenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GenerateResponse:
    """Run the tutor agent for a single prompt, persisting any generated quiz."""
    observability.check_ceiling(db, current_user.id)

    verdict = moderation.check(payload.prompt)
    if verdict.flagged:
        raise HTTPException(status_code=400, detail=verdict.reason)

    history = payload.chat_history[-settings.max_chat_history :]
    prompt = payload.prompt
    if history:
        condensed = "\n".join(
            f"{m.get('sender', 'user')}: {m.get('text', '')}" for m in history
        )
        prompt = f"Conversation so far:\n{condensed}\n\nNew message: {payload.prompt}"

    agent_payload, meta = orchestrator.tutor_turn(
        prompt=prompt,
        level=payload.level or current_user.level,
        name=current_user.name,
        goals=current_user.goals,
        interests=current_user.interests,
    )

    observability.record_run(
        db,
        user_id=current_user.id,
        flow="agents",
        step="generate",
        agent="tutor",
        prompt_tokens=int(meta.get("prompt_tokens", 0)),
        completion_tokens=int(meta.get("completion_tokens", 0)),
    )

    quiz = None
    if agent_payload.questions:
        session_id = f"adhoc_{current_user.id}"
        stored = quiz_service.persist_practice_questions(
            db, learner_id=current_user.id, session_id=session_id, payload=agent_payload
        )
        quiz = quiz_service.public_quiz(agent_payload.title, agent_payload.description, stored)

    return GenerateResponse(
        text=agent_payload.text_response,
        quiz=quiz,
        meta={"model": settings.ai_model_name},
    )
