"""Stateless agent endpoints (tutor generation)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.agents import orchestrator
from app.core.config import settings
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.agent import GenerateRequest, GenerateResponse

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/generate", response_model=GenerateResponse)
def generate(
    payload: GenerateRequest, current_user: User = Depends(get_current_user)
) -> GenerateResponse:
    """Run the tutor agent for a single prompt without persisting to chat history."""
    history = payload.chat_history[-settings.max_chat_history :]
    prompt = payload.prompt
    if history:
        condensed = "\n".join(
            f"{m.get('sender', 'user')}: {m.get('text', '')}" for m in history
        )
        prompt = f"Conversation so far:\n{condensed}\n\nNew message: {payload.prompt}"

    result = orchestrator.tutor_turn(
        prompt=prompt,
        level=payload.level or current_user.level,
        name=current_user.name,
        goals=current_user.goals,
        interests=current_user.interests,
    )
    return GenerateResponse(data=result, meta={"model": settings.ai_model_name})
