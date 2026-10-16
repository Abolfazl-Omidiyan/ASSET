"""Tutor chat endpoints — persistence + agent turn (buffered and streamed)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agents import moderation, orchestrator
from app.agents.providers import AgentError, AgentNotConfigured, is_configured
from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.db.session import SessionLocal
from app.models.user import User
from app.schemas.chat import ChatMessageIn, ChatMessageOut, SessionSummary, TutorReply
from app.services import (
    chat_service,
    memory_service,
    observability,
    progress_service,
    quiz_service,
)

router = APIRouter(prefix="/chat", tags=["chat"])


def _memory_context(db: Session, user: User, query: str | None = None) -> str | None:
    """Fold the learner profile and retrieved long-term memories into one block.

    ``query`` is the learner's current message; it steers relevance ranking so the
    most on-topic memories surface first. Teachers get no block: their stored
    memories are learner notes and would distort the teaching-assistant prompt.
    """
    if getattr(user, "role", "learner") != "learner":
        return None

    parts: list[str] = []
    profile = progress_service.get_memory(db, user.id)
    if profile:
        parts.extend(p for p in (profile.weakness_identified, profile.successful_strategy) if p)
    recalled = memory_service.render_context(db, learner_id=user.id, query=query)
    if recalled:
        parts.append(recalled)
    return " | ".join(parts) or None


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
    observability.check_ceiling(db, current_user.id)

    verdict = moderation.check(payload.text)
    if verdict.flagged:
        raise HTTPException(status_code=400, detail=verdict.reason)

    chat_service.add_message(db, current_user.id, payload.session_id, "user", payload.text)

    agent_payload, meta = orchestrator.structured_turn(
        prompt=payload.text,
        level=current_user.level,
        name=current_user.name,
        goals=current_user.goals,
        interests=current_user.interests,
        memory_context=_memory_context(db, current_user, payload.text),
        role=current_user.role,
    )

    observability.record_run(
        db,
        user_id=current_user.id,
        flow="tutor",
        step="turn",
        agent="tutor",
        prompt_tokens=int(meta.get("prompt_tokens", 0)),
        completion_tokens=int(meta.get("completion_tokens", 0)),
    )

    chat_service.add_message(
        db, current_user.id, payload.session_id, "agent", agent_payload.text_response
    )

    quiz = None
    if agent_payload.questions:
        stored = quiz_service.persist_practice_questions(
            db,
            learner_id=current_user.id,
            session_id=payload.session_id,
            payload=agent_payload,
        )
        quiz = quiz_service.public_quiz(
            agent_payload.title, agent_payload.description, stored, agent_payload.kind
        )

    return TutorReply(
        text=agent_payload.text_response,
        quiz=quiz,
        meta={"model": settings.tutor_model, "attempts": meta.get("attempts", 1)},
    )


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/stream")
def stream_message(
    payload: ChatMessageIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """SSE variant of :func:`send_message`.

    Conversational turns stream token deltas; quiz requests short-circuit to the
    structured path and emit a single ``quiz`` event (so answers stay server-side).
    """
    if not is_configured():
        raise AgentNotConfigured(
            "No AI_API_KEY configured. Add it to apps/api/.env to enable agent generation."
        )

    observability.check_ceiling(db, current_user.id)
    verdict = moderation.check(payload.text)
    if verdict.flagged:
        raise HTTPException(status_code=400, detail=verdict.reason)

    chat_service.add_message(db, current_user.id, payload.session_id, "user", payload.text)

    snapshot = {
        "user_id": current_user.id,
        "name": current_user.name,
        "level": current_user.level,
        "role": current_user.role,
        "goals": current_user.goals,
        "interests": current_user.interests,
        "session_id": payload.session_id,
        "text": payload.text,
        "memory_context": _memory_context(db, current_user, payload.text),
    }

    def event_stream():
        session = SessionLocal()
        try:
            text = snapshot["text"]
            if orchestrator.wants_quiz(text):
                # Instant acknowledgement: the structured turn is buffered (no
                # token deltas), so tell the UI what's happening right away.
                yield _sse(
                    "status",
                    {
                        "text": "Setting up your word-order game…"
                        if orchestrator.wants_game(text)
                        else "Writing your quiz…"
                    },
                )
                agent_payload, meta = orchestrator.structured_turn(
                    prompt=snapshot["text"],
                    level=snapshot["level"],
                    name=snapshot["name"],
                    goals=snapshot["goals"],
                    interests=snapshot["interests"],
                    memory_context=snapshot["memory_context"],
                    role=snapshot["role"],
                )
                observability.record_run(
                    session,
                    user_id=snapshot["user_id"],
                    flow="tutor",
                    step="turn",
                    agent="tutor",
                    prompt_tokens=int(meta.get("prompt_tokens", 0)),
                    completion_tokens=int(meta.get("completion_tokens", 0)),
                )
                chat_service.add_message(
                    session, snapshot["user_id"], snapshot["session_id"], "agent",
                    agent_payload.text_response,
                )
                quiz = None
                if agent_payload.questions:
                    stored = quiz_service.persist_practice_questions(
                        session,
                        learner_id=snapshot["user_id"],
                        session_id=snapshot["session_id"],
                        payload=agent_payload,
                    )
                    quiz = quiz_service.public_quiz(
                        agent_payload.title, agent_payload.description, stored, agent_payload.kind
                    )
                yield _sse("delta", {"text": agent_payload.text_response})
                if quiz is not None:
                    yield _sse("quiz", quiz.model_dump())
                yield _sse("done", {"text": agent_payload.text_response})
                return

            # Conversational turn: ack immediately, then stream token deltas.
            yield _sse("status", {"text": "Thinking…"})
            buffer: list[str] = []
            for chunk in orchestrator.stream_tutor_reply(
                prompt=snapshot["text"],
                level=snapshot["level"],
                name=snapshot["name"],
                goals=snapshot["goals"],
                interests=snapshot["interests"],
                memory_context=snapshot["memory_context"],
                role=snapshot["role"],
            ):
                buffer.append(chunk)
                yield _sse("delta", {"text": chunk})

            full_text = "".join(buffer).strip() or "Let's keep practising!"
            chat_service.add_message(
                session, snapshot["user_id"], snapshot["session_id"], "agent", full_text
            )
            observability.record_run(
                session,
                user_id=snapshot["user_id"],
                flow="tutor",
                step="stream",
                agent="tutor",
            )
            yield _sse("done", {"text": full_text})
        except AgentError as exc:
            yield _sse("error", {"detail": str(exc), "code": "agent_error"})
        except Exception as exc:  # pragma: no cover - defensive
            yield _sse("error", {"detail": f"Unexpected agent error: {exc}", "code": "agent_error"})
        finally:
            session.close()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        # Keep proxies/tunnels (ngrok, Cloudflare, nginx) from buffering or
        # gzip-compressing the stream: compressing an SSE body delays every
        # event until the response ends, so the chat would appear to hang.
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/_limits")
def limits() -> dict[str, int]:
    """Expose configured guardrail limits for the client."""
    return {"max_prompt_len": settings.max_prompt_len, "max_chat_history": settings.max_chat_history}
