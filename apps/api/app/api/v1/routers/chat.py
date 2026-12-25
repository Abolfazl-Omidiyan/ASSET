"""Tutor chat endpoints — persistence + agent turn (buffered and streamed)."""

from __future__ import annotations

import json
import logging
import threading
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agents import chat_router, llm, moderation, orchestrator
from app.agents.llm import STREAM_PING
from app.agents.providers import AgentError, AgentNotConfigured, is_configured
from app.core.config import settings
from app.core.deps import get_current_user, get_db
from app.core.logging import request_id_var
from app.db.session import SessionLocal
from app.models.user import User
from app.schemas.chat import ChatMessageIn, ChatMessageOut, SessionSummary, TutorReply
from app.services import (
    chat_service,
    iteration_service,
    memory_service,
    observability,
    progress_service,
    quiz_service,
)

router = APIRouter(prefix="/chat", tags=["chat"])
logger = logging.getLogger("asset.chat")

# Turns kept for a lightweight pleasantry reply.
_SIMPLE_HISTORY_LIMIT = 6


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
    chat_service.reject_studio_session(db, payload.session_id)
    observability.check_ceiling(db, current_user.id, surface="companion")

    verdict = moderation.check(payload.text)
    if verdict.flagged:
        raise HTTPException(status_code=400, detail=verdict.reason)

    text = payload.text
    if payload.attachment:
        text += f"\n[Attached image: {payload.attachment.name}]"
    # Continuity: read the recent conversation BEFORE the current turn is
    # persisted, so the prompt's history excludes the message being answered.
    history = chat_service.recent_for_prompt(
        db, current_user.id, payload.session_id, settings.max_chat_history
    )
    _atts = ([{"name": payload.attachment.name, "mime": payload.attachment.mime, "data": payload.attachment.data}] if payload.attachment else None)
    chat_service.add_message(db, current_user.id, payload.session_id, "user", text, attachments=_atts)

    render_prompt = _prompt_renderer(db)

    if payload.attachment:
        # Photo turn: a conversational reply that reacts to the image.
        agent_text, meta = orchestrator.image_tutor_reply(
            prompt=payload.text,
            level=current_user.level,
            name=current_user.name,
            goals=current_user.goals,
            interests=current_user.interests,
            memory_context=_memory_context(db, current_user, payload.text),
            role=current_user.role,
            images=[payload.attachment.data],
            history=history,
            render_prompt=render_prompt,
        )
        chat_service.add_message(
            db,
            current_user.id,
            payload.session_id,
            "agent",
            agent_text,
            kind=chat_service.KIND_IMAGE,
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
        return TutorReply(
            text=agent_text,
            meta={
                "model": settings.tutor_model,
                "attempts": meta.get("attempts", 1),
                "skill": "image",
            },
        )

    # Which activity the matched skill implies (for the memory directive).
    skill = orchestrator.resolve_skill(payload.text, current_user.role)
    if skill is None:
        # No structured intent (teacher soft mentions included): plain chat.
        agent_payload, meta = orchestrator.tutor_turn(
            prompt=payload.text,
            level=current_user.level,
            name=current_user.name,
            goals=current_user.goals,
            interests=current_user.interests,
            memory_context=_memory_context(db, current_user, payload.text),
            role=current_user.role,
            history=history,
            render_prompt=render_prompt,
        )
    elif skill.kind == "lesson_plan":
        plan, meta = orchestrator.structured_turn(
            prompt=payload.text,
            level=current_user.level,
            name=current_user.name,
            goals=current_user.goals,
            interests=current_user.interests,
            memory_context=_memory_context(db, current_user, payload.text),
            skill=skill,
            role=current_user.role,
            history=history,
            render_prompt=render_prompt,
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
            db,
            current_user.id,
            payload.session_id,
            "agent",
            plan.text_response or plan.title,
            kind=chat_service.KIND_PLAN,
            quiz_title=plan.title,
            plan_json=plan.model_dump_json(),
        )
        return TutorReply(
            text=plan.text_response or plan.title,
            plan=plan,
            meta={"model": settings.tutor_model, "attempts": meta.get("attempts", 1)},
        )
    else:
        activity_kind = ("word_order" if skill.kind == "word_order" else "mcq")
        agent_payload, meta = orchestrator.structured_turn(
            prompt=payload.text,
            level=current_user.level,
            name=current_user.name,
            goals=current_user.goals,
            interests=current_user.interests,
            memory_context=_memory_context(db, current_user, payload.text),
            skill=skill,
            role=current_user.role,
            directive=_quiz_directive(db, current_user, agent_kind=activity_kind),
            history=history,
            render_prompt=render_prompt,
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

    quiz = None
    quiz_group = chat_service.new_quiz_group() if agent_payload.questions else None
    chat_service.add_message(
        db,
        current_user.id,
        payload.session_id,
        "agent",
        agent_payload.text_response,
        kind=chat_service.KIND_GAME if agent_payload.kind == "word_order" else chat_service.KIND_QUIZ,
        quiz_group=quiz_group,
        quiz_title=agent_payload.title or None,
        quiz_kind=agent_payload.kind or "mcq",
    )
    if agent_payload.questions:
        stored = quiz_service.persist_practice_questions(
            db,
            learner_id=current_user.id,
            session_id=payload.session_id,
            payload=agent_payload,
            quiz_group=quiz_group,
        )
        if stored:
            quiz = quiz_service.public_quiz(
                agent_payload.title, agent_payload.description, stored, agent_payload.kind
            )

    return TutorReply(
        text=agent_payload.text_response,
        quiz=quiz,
        meta={"model": settings.tutor_model, "attempts": meta.get("attempts", 1)},
    )


def _prompt_renderer(db: Session):
    """Bind the DB to the versioned-prompt renderer for this request (8C)."""
    return lambda key, vars: iteration_service.render_prompt(db, key, vars)


def _quiz_directive(db: Session, user: User, *, agent_kind: str | None) -> str | None:
    """Build the memory-driven directive for an activity turn.

    Reads the learner's weakest skill (from real mastery records) and the kind
    of the previous activity (the agent's own memory of what it last served),
    so every generated game/quiz aims at what needs work and differs from the
    previous one. The 8C policy layer may add a focus-weight line on top.
    """
    if getattr(user, "role", "learner") != "learner":
        return None
    progress = progress_service.get_progress(db, user.id)
    weak = min(
        (s for s in progress.skills if s.attempts > 0),
        key=lambda s: s.score,
        default=None,
    )
    directive = orchestrator.memory_directive(
        weakest_skill=weak.skill if weak else None,
        weakest_mastery=weak.score if weak else None,
        last_kind=chat_service.last_activity_kind(db, user.id),
        kind=agent_kind,
    )
    policy_line = iteration_service.policy_directive(
        db, skill=weak.skill if weak else None, kind=agent_kind
    )
    if policy_line:
        directive = f"{directive}\n{policy_line}" if directive else policy_line
    return directive


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ok = chat_service.delete_session(db, current_user.id, session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found")
    return None


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


_SSE_PING = ": ping\n\n"


def _ping_keepalive(work, *, heartbeat_s: float, dead_s: float):
    """Run a blocking LLM turn, yielding ``None`` pings while it computes.

    Buffered branches (quiz, lesson plan, image fallback) otherwise send one
    status event and then go silent for the whole provider call — long enough
    for some tunnels to close the response, which the client renders as an
    eternal spinner. The work keeps running in its thread; if it outlives
    ``dead_s`` the iteration ends with an AgentError (the caller's handler
    turns that into a visible SSE error event).
    """
    outcome: dict = {}
    control = llm.TurnControl(deadline_s=dead_s)

    def run() -> None:
        llm.bind_turn_control(control)
        try:
            outcome["value"] = work()
        except BaseException as exc:  # noqa: BLE001 - relayed to the consumer
            outcome["error"] = exc
        finally:
            llm.bind_turn_control(None)

    thread = threading.Thread(target=run, name="asset-sse-work", daemon=True)
    started = time.monotonic()
    thread.start()
    try:
        while thread.is_alive():
            thread.join(timeout=heartbeat_s)
            if thread.is_alive() and time.monotonic() - started > dead_s:
                raise AgentError("The AI took too long for this request — please try again.")
            if thread.is_alive():
                yield None  # ping
    finally:
        # Deadline expired or the client went away: the retry loop must not
        # start another provider attempt (the in-flight one still finishes).
        control.cancelled.set()
    if "error" in outcome:
        raise outcome["error"]
    yield outcome["value"]  # single terminal item — the work's result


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
    chat_service.reject_studio_session(db, payload.session_id)
    if not is_configured("companion"):
        raise AgentNotConfigured(
            "No API key configured for the companion surface. Add "
            "COMPANION_AI_API_KEY (or the legacy AI_API_KEY) to enable agent generation."
        )

    observability.check_ceiling(db, current_user.id, surface="companion")
    verdict = moderation.check(payload.text)
    if verdict.flagged:
        raise HTTPException(status_code=400, detail=verdict.reason)

    started = time.perf_counter()
    request_id = request_id_var.get()
    text = payload.text
    if payload.attachment:
        text += f"\n[Attached image: {payload.attachment.name}]"

    # Deterministic routing first: a pleasantry needs neither the full tutor
    # prompt nor memory retrieval, while skills/attachments stay on the agent
    # path. No model or database call is spent on the decision.
    skill = orchestrator.resolve_skill(text, current_user.role)
    route = chat_router.classify_turn(
        text,
        has_skill=skill is not None,
        has_attachment=payload.attachment is not None,
    )
    # Continuity: read the recent conversation BEFORE the current turn is
    # persisted, so the prompt's history excludes the message being answered.
    history = chat_service.recent_for_prompt(
        db,
        current_user.id,
        payload.session_id,
        _SIMPLE_HISTORY_LIMIT if route == chat_router.SIMPLE else settings.max_chat_history,
    )
    history_done = time.perf_counter()
    _atts = ([{"name": payload.attachment.name, "mime": payload.attachment.mime, "data": payload.attachment.data}] if payload.attachment else None)
    chat_service.add_message(db, current_user.id, payload.session_id, "user", text, attachments=_atts)

    # All request-scoped work that touches ``db`` happens here, before the SSE
    # stream starts: mid-stream dependency sessions are not guaranteed to stay
    # across the response lifetime.
    plan_requested = skill is not None and skill.kind == "lesson_plan"
    will_quiz = skill is not None and not plan_requested
    activity_kind = (
        ("word_order" if skill.kind == "word_order" else "mcq") if will_quiz else None
    )
    # The directive only feeds structured quiz turns; computing it (three
    # queries) for chat/greetings was pure overhead.
    directive = (
        _quiz_directive(db, current_user, agent_kind=activity_kind)
        if will_quiz
        else None
    )
    render = _prompt_renderer(db)
    memory_context = (
        None
        if route == chat_router.SIMPLE or payload.attachment
        else _memory_context(db, current_user, payload.text)
    )
    context_done = time.perf_counter()

    snapshot = {
        "user_id": current_user.id,
        "name": current_user.name,
        "level": current_user.level,
        "role": current_user.role,
        "goals": current_user.goals,
        "interests": current_user.interests,
        "session_id": payload.session_id,
        "text": payload.text,
        "attachment": payload.attachment.model_dump() if payload.attachment else None,
        "memory_context": memory_context,
        "will_quiz": will_quiz,
        "skill": skill,
        "route": route,
        "history": history,
        "directive": directive,
        "request_id": request_id,
        "timing": {
            "start": started,
            "history_ms": round((history_done - started) * 1000, 1),
            "context_ms": round((context_done - history_done) * 1000, 1),
        },
    }

    def event_stream():
        # NOTE: every pre-yield statement stays inside try — a raise here would
        # otherwise be sent as a headers-only 200 the client treats as "stream
        # ended with nothing", i.e. the eternal-spinner experience.
        session = None
        first_token_at: list[float | None] = [None]

        def note_first_token() -> None:
            if first_token_at[0] is None:
                first_token_at[0] = time.perf_counter()

        try:
            session = SessionLocal()
            text = snapshot["text"]
            if snapshot["attachment"]:
                # Photo turn: a conversational multimodal reply, streamed.
                yield _sse("status", {"text": "Looking at your photo…"})
                buffer: list[str] = []
                try:
                    for chunk in orchestrator.stream_tutor_reply(
                        prompt=snapshot["text"],
                        level=snapshot["level"],
                        name=snapshot["name"],
                        goals=snapshot["goals"],
                        interests=snapshot["interests"],
                        memory_context=snapshot["memory_context"],
                        role=snapshot["role"],
                        images=[snapshot["attachment"]["data"]],
                        history=snapshot["history"],
                        render_prompt=render,
                    ):
                        if chunk is STREAM_PING:
                            yield _SSE_PING
                            continue
                        buffer.append(chunk)
                        yield _sse("delta", {"text": chunk})
                except AgentError:
                    if not buffer:
                        fallback, _meta = None, None
                        for item in _ping_keepalive(
                            lambda: orchestrator.image_tutor_reply(
                                prompt=snapshot["text"],
                                level=snapshot["level"],
                                name=snapshot["name"],
                                goals=snapshot["goals"],
                                interests=snapshot["interests"],
                                memory_context=snapshot["memory_context"],
                                role=snapshot["role"],
                                images=[snapshot["attachment"]["data"]],
                                history=snapshot["history"],
                                render_prompt=render,
                            ),
                            heartbeat_s=settings.ai_stream_heartbeat_s,
                            dead_s=max(settings.agent_turn_deadline_s, settings.ai_stream_silence_s),
                        ):
                            if item is None:
                                yield _SSE_PING
                                continue
                            fallback, _meta = item
                            break
                        buffer = [fallback]
                        yield _sse("delta", {"text": fallback})
                full_text = "".join(buffer).strip() or "Nice photo!"
                chat_service.add_message(
                    session,
                    snapshot["user_id"],
                    snapshot["session_id"],
                    "agent",
                    full_text,
                    kind=chat_service.KIND_IMAGE,
                )
                yield _sse("done", {"text": full_text})
                return

            if snapshot["route"] == chat_router.SIMPLE:
                # Lightweight path: short persona + last few turns, one direct
                # provider call. No memory retrieval, skills or tools.
                yield _sse("status", {"text": "Thinking…"})
                buffer: list[str] = []
                for chunk in orchestrator.stream_simple_reply(
                    prompt=snapshot["text"],
                    name=snapshot["name"],
                    level=snapshot["level"],
                    history=snapshot["history"],
                ):
                    if chunk is STREAM_PING:
                        yield _SSE_PING
                        continue
                    note_first_token()
                    buffer.append(chunk)
                    yield _sse("delta", {"text": chunk})

                full_text = "".join(buffer).strip() or "Hi! What would you like to practise?"
                chat_service.add_message(
                    session, snapshot["user_id"], snapshot["session_id"], "agent", full_text
                )
                observability.record_run(
                    session,
                    user_id=snapshot["user_id"],
                    flow="tutor",
                    step="quick",
                    agent="tutor",
                )
                yield _sse("done", {"text": full_text})
                return

            plan_skill = snapshot.get("skill")
            if plan_skill is not None and plan_skill.kind == "lesson_plan":
                # Teacher document: one buffered structured call, then a plan
                # card the UI can render (and the history can rebuild).
                yield _sse("status", {"text": "Drafting your lesson plan…"})
                plan, meta = None, None
                for item in _ping_keepalive(
                    lambda: orchestrator.structured_turn(
                        prompt=snapshot["text"],
                        level=snapshot["level"],
                        name=snapshot["name"],
                        goals=snapshot["goals"],
                        interests=snapshot["interests"],
                        memory_context=snapshot["memory_context"],
                        skill=plan_skill,
                        role=snapshot["role"],
                        history=snapshot["history"],
                        render_prompt=render,
                    ),
                    heartbeat_s=settings.ai_stream_heartbeat_s,
                    dead_s=max(settings.agent_turn_deadline_s, settings.ai_stream_silence_s),
                ):
                    if item is None:
                        yield _SSE_PING
                        continue
                    plan, meta = item
                    break
                observability.record_run(
                    session,
                    user_id=snapshot["user_id"],
                    flow="tutor",
                    step="turn",
                    agent="tutor",
                    prompt_tokens=int(meta.get("prompt_tokens", 0)),
                    completion_tokens=int(meta.get("completion_tokens", 0)),
                )
                summary = plan.text_response or plan.title
                chat_service.add_message(
                    session,
                    snapshot["user_id"],
                    snapshot["session_id"],
                    "agent",
                    summary,
                    kind=chat_service.KIND_PLAN,
                    quiz_title=plan.title,
                    plan_json=plan.model_dump_json(),
                )
                yield _sse("delta", {"text": summary})
                yield _sse("plan", plan.model_dump())
                yield _sse("done", {"text": summary})
                return

            if snapshot["will_quiz"]:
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
                agent_payload, meta = None, None
                for item in _ping_keepalive(
                    lambda: orchestrator.structured_turn(
                        prompt=snapshot["text"],
                        level=snapshot["level"],
                        name=snapshot["name"],
                        goals=snapshot["goals"],
                        interests=snapshot["interests"],
                        memory_context=snapshot["memory_context"],
                        role=snapshot["role"],
                        directive=snapshot["directive"],
                        history=snapshot["history"],
                        render_prompt=render,
                    ),
                    heartbeat_s=settings.ai_stream_heartbeat_s,
                    dead_s=max(settings.agent_turn_deadline_s, settings.ai_stream_silence_s),
                ):
                    if item is None:
                        yield _SSE_PING
                        continue
                    agent_payload, meta = item
                    break
                observability.record_run(
                    session,
                    user_id=snapshot["user_id"],
                    flow="tutor",
                    step="turn",
                    agent="tutor",
                    prompt_tokens=int(meta.get("prompt_tokens", 0)),
                    completion_tokens=int(meta.get("completion_tokens", 0)),
                )
                quiz_group = chat_service.new_quiz_group() if agent_payload.questions else None
                chat_service.add_message(
                    session, snapshot["user_id"], snapshot["session_id"], "agent",
                    agent_payload.text_response,
                    kind=chat_service.KIND_GAME if agent_payload.kind == "word_order" else chat_service.KIND_QUIZ,
                    quiz_group=quiz_group,
                    quiz_title=agent_payload.title or None,
                    quiz_kind=agent_payload.kind or "mcq",
                )
                quiz = None
                if agent_payload.questions:
                    stored = quiz_service.persist_practice_questions(
                        session,
                        learner_id=snapshot["user_id"],
                        session_id=snapshot["session_id"],
                        payload=agent_payload,
                        quiz_group=quiz_group,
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
                history=snapshot["history"],
                render_prompt=render,
            ):
                if chunk is STREAM_PING:
                    yield _SSE_PING
                    continue
                note_first_token()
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
            timing = snapshot["timing"]
            ttft_ms = (
                round((first_token_at[0] - timing["start"]) * 1000, 1)
                if first_token_at[0] is not None
                else None
            )
            # Structured timing only: no message content or user data.
            logger.info(
                "chat_turn request_id=%s route=%s history_ms=%s context_ms=%s ttft_ms=%s total_ms=%s",
                snapshot["request_id"],
                snapshot["route"],
                timing["history_ms"],
                timing["context_ms"],
                ttft_ms,
                round((time.perf_counter() - timing["start"]) * 1000, 1),
            )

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
