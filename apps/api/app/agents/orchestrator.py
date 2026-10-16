"""Agent orchestration.

Two flows live here:

1. **Tutor** (student-facing) — single structured turn plus a streaming variant.
2. **Content pipeline** (teacher-facing) — Planner → Generator → Verifier, with
   bounded regeneration when the Verifier rejects a draft.

The pipeline calls out to :mod:`app.agents.llm`; callers may pass an ``on_step``
callback to record observability + cost data (see
:mod:`app.services.observability`).
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from app.agents import generator, planner, verifier
from app.agents.llm import complete_json
from app.agents.planner import CEFR_GUIDE, ModulePlan
from app.core.config import settings
from app.schemas.agent import AgentPayload
from app.services.grading import normalize_agent_payload

logger = logging.getLogger("asset.agents.orchestrator")

StepCallback = Callable[[dict], None]

# Graded multiple-choice quiz.
_QUIZ_INTENT = re.compile(
    r"\b(quiz|quizzes|test me|exam|assess me|grade me|multiple[- ]choice|mcq)\b",
    re.IGNORECASE,
)

# Interactive word game (drag-and-drop sentence building, unscramble, etc.).
_GAME_INTENT = re.compile(
    r"\b(word game|wordgame|hangman|unscramble|jumble|anagram|word puzzle|"
    r"sentence builder|sentence scramble|word order|fill in the blank|"
    r"play a game|play a word|drag and drop)\b",
    re.IGNORECASE,
)


def wants_quiz(text: str) -> bool:
    """Heuristic intent check: does this message ask for a structured activity?

    True for both graded quizzes and interactive word games — i.e. anything that
    needs the *structured* (non-conversational) agent path. Deliberately strict:
    bare words like "practice" or "exercise" must not hijack a normal chat turn
    into the slower JSON path.
    """
    return bool(_QUIZ_INTENT.search(text or "") or _GAME_INTENT.search(text or ""))


def wants_game(text: str) -> bool:
    """True when the learner asks for an interactive (drag-and-drop) word game."""
    return bool(_GAME_INTENT.search(text or ""))


# --- Tutor -------------------------------------------------------------------


def _tutor_system_prompt(
    *,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None,
    mode: str = "quiz",
) -> str:
    system_prompt = (
        f"You are ASSET's AI Language Guide tutoring {name}.\n"
        f"Learner benchmark: {CEFR_GUIDE.get(level, 'CEFR B1')}\n"
        f"Learner goals: '{goals or 'Professional English mastery'}'\n"
        f"Learner interests: '{interests or 'General technology & business'}'\n"
    )
    if memory_context:
        system_prompt += f"Prior tutoring memory: {memory_context}\n"
    if mode == "game":
        system_prompt += (
            "\nWORD-ORDER GAME: the learner wants an interactive word game.\n"
            "Produce exactly 3 word-order items. For each item:\n"
            "- `question`: a short instruction, e.g. 'Arrange the words to make a sentence.'\n"
            "- `answer`: ONE correct, natural English sentence (3-8 words)\n"
            "- `explanation`: why this word order is right (max 15 words)\n"
            "- `skill`: 'Word order'\n"
            "Do NOT include `options` — the server shuffles the words itself.\n"
            'Respond ONLY with strict JSON: {"kind": "word_order", "text_response": "reply", '
            '"title": "...", "description": "...", "questions": [{"id": 1, "question": "...", '
            '"answer": "...", "explanation": "...", "skill": "Word order"}]}'
        )
        return system_prompt

    system_prompt += (
        "\nBEHAVIOR RULES:\n"
        f"1. CASUAL CHAT: greet {name} warmly; keep `questions` an empty list.\n"
        "2. GAMES & QUIZZES: when asked to play a game or be quizzed, produce exactly 3 "
        "multiple-choice questions. Each question MUST have id, question, options (4), "
        "answer (the exact option string), explanation and skill. Keep every "
        "`explanation` under 15 words.\n"
        "3. Respond ONLY with strict JSON:\n"
        '{"kind": "mcq", "text_response": "reply", "title": "...", "questions": []}'
    )
    return system_prompt


def tutor_turn(
    *,
    prompt: str,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None = None,
    mode: str = "quiz",
) -> tuple[AgentPayload, dict]:
    """Student-facing tutor reply (conversational turns + on-demand activities)."""
    system_prompt = _tutor_system_prompt(
        level=level,
        name=name,
        goals=goals,
        interests=interests,
        memory_context=memory_context,
        mode=mode,
    )
    result = complete_json(
        system_prompt,
        prompt,
        temperature=0.6,
        max_tokens=settings.quiz_max_tokens,
        model=settings.tutor_model,
        disable_thinking=True,
    )
    payload = normalize_agent_payload(result.data)
    meta = {
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "attempts": result.attempts,
    }
    return payload, meta


def stream_tutor_reply(
    *,
    prompt: str,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None = None,
) -> Iterator[str]:
    """Yield a plain-text conversational reply (no quiz JSON) for streaming."""
    system_prompt = (
        f"You are ASSET's AI Language Guide tutoring {name}. "
        f"Learner benchmark: {CEFR_GUIDE.get(level, 'CEFR B1')}. "
        f"Goals: '{goals or 'Professional English mastery'}'. "
        f"Interests: '{interests or 'General technology & business'}'. "
    )
    if memory_context:
        system_prompt += f"Prior tutoring memory: {memory_context}. "
    system_prompt += (
        "Reply conversationally in markdown. Be warm, concise (2-4 sentences), and "
        "teaching-focused. Do not output JSON. If the learner wants a graded quiz or "
        "game, invite them to tap a practice button."
    )
    from app.agents.llm import stream as _stream

    yield from _stream(
        system_prompt, prompt, temperature=0.7, model=settings.tutor_model, disable_thinking=True
    )


# --- Content pipeline --------------------------------------------------------


@dataclass
class PipelineOutcome:
    payload: AgentPayload
    plan: ModulePlan
    verification: verifier.VerificationResult
    confidence: float
    status: str  # "verified" | "needs_review"
    issues: list[dict] = field(default_factory=list)
    steps: int = 0


def build_module(
    *,
    prompt: str,
    level: str,
    module_type: str,
    on_step: StepCallback | None = None,
) -> PipelineOutcome:
    """Run Planner → Generator → Verifier, regenerating once if rejected."""
    steps = 0

    def emit(step: str, agent: str, started: float, status: str, pt: int = 0, ct: int = 0) -> None:
        if on_step is None:
            return
        on_step(
            {
                "step": step,
                "agent": agent,
                "status": status,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "prompt_tokens": pt,
                "completion_tokens": ct,
            }
        )

    # 1. Plan
    started = time.perf_counter()
    module_plan, pt, ct = planner.plan(prompt=prompt, level=level, module_type=module_type)
    steps += 1
    emit("plan", "planner", started, "ok", pt, ct)

    extra_guidance: str | None = None
    payload: AgentPayload | None = None
    verification: verifier.VerificationResult | None = None

    for attempt in range(2):  # initial + one regeneration
        started = time.perf_counter()
        payload, result = generator.generate(
            plan=module_plan,
            prompt=prompt,
            level=level,
            module_type=module_type,
            extra_guidance=extra_guidance,
        )
        steps += 1
        emit(
            "generate" if attempt == 0 else "regenerate",
            "generator",
            started,
            "ok",
            result.prompt_tokens,
            result.completion_tokens,
        )

        started = time.perf_counter()
        verification = verifier.verify(payload=payload, level=level, module_type=module_type)
        steps += 1
        emit(
            "verify",
            "verifier",
            started,
            "passed" if verification.passed else "rejected",
            verification.prompt_tokens,
            verification.completion_tokens,
        )

        if verification.passed:
            break

        # Feed the verifier's errors back to the generator for one more try.
        extra_guidance = "; ".join(
            i.message for i in verification.issues if i.severity == "error"
        ) or None

    assert payload is not None and verification is not None  # loop always runs

    status = "verified" if verification.passed else "needs_review"
    logger.info(
        "content pipeline finished",
        extra={"status": status, "score": verification.score, "steps": steps},
    )
    return PipelineOutcome(
        payload=payload,
        plan=module_plan,
        verification=verification,
        confidence=verification.score,
        status=status,
        issues=[i.model_dump() for i in verification.issues],
        steps=steps,
    )


__all__ = [
    "tutor_turn",
    "stream_tutor_reply",
    "build_module",
    "wants_quiz",
    "wants_game",
    "PipelineOutcome",
    "settings",
]
