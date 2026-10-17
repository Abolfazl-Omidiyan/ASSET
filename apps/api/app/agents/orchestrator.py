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
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from app.agents import generator, planner, skills, verifier
from app.agents.llm import complete_json
from app.agents.planner import CEFR_GUIDE, ModulePlan
from app.agents.providers import AgentError
from app.agents.skills import Skill, SkillContext
from app.core.config import settings
from app.schemas.agent import AgentPayload
from app.services import iteration_service
from app.services.grading import normalize_agent_payload

logger = logging.getLogger("asset.agents.orchestrator")

StepCallback = Callable[[dict], None]

# Versioned-prompt renderer: (key, vars) -> str, DB-backed via
# :mod:`app.services.iteration_service`; ``None`` falls back to the in-code
# defaults so tests and offline flows need no database.
PromptRenderer = Callable[[str, dict[str, str]], str]


def wants_quiz(text: str) -> bool:
    """Heuristic intent check: does this message ask for a structured activity?

    Resolved through the skill registry (:mod:`app.agents.skills`), so newly
    registered capabilities are recognised without touching this module. True for
    graded quizzes and interactive games — anything needing the *structured*
    (non-conversational) agent path. Deliberately strict: bare words like
    "practice" or "exercise" must not hijack a normal chat turn into the slower
    JSON path.
    """
    return skills.structured(text) is not None


def wants_game(text: str) -> bool:
    """True when the learner asks for an interactive (drag-and-drop) word game."""
    skill = skills.structured(text)
    return bool(skill and skill.kind == "word_order")


# --- Tutor -------------------------------------------------------------------


# Rules that keep the tutor a *conversation partner* rather than a drill machine.
# Versioned since Phase 8C: the block lives in ``iteration_service`` as the
# ``tutor.rules`` prompt version (in-code default + DB-overridable), so teachers
# can audit and revise how the tutor behaves without a deploy.


# How the tutor should *speak* at each level. ``CEFR_GUIDE`` describes the content
# a level implies; this describes the register of the reply itself. Learners
# reported that the agent lectured in the same voice whatever level they were on,
# so the instructions are deliberately concrete and checkable.
_LEVEL_VOICE = {
    "Beginner": (
        "A1-A2. Short sentences (about 12 words maximum), one idea each. "
        "High-frequency words only. Present and simple past tense. Ask one short "
        "question at a time, and gloss any new word inside the same sentence."
    ),
    "Intermediate": (
        "B1-B2. Everyday and professional vocabulary. Mix short and compound "
        "sentences. Introduce about one idiomatic expression per reply and make its "
        "meaning clear from context."
    ),
    "Advanced": (
        "C1-C2. Full register range: nuance, idiom, irony, subordinate clauses. Do "
        "not simplify. Challenge vague claims and ask the learner to justify their "
        "opinion with precise vocabulary."
    ),
}


def _tutor_system_prompt(
    *,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None,
    skill: Skill | None = None,
    role: str = "learner",
    render_prompt: PromptRenderer | None = None,
) -> str:
    # Versioned prompts (8C): the persona + tutor rules come from the prompt
    # registry, falling back to the in-code defaults when no renderer is bound.
    render = render_prompt or iteration_service.default_render
    if role in ("teacher", "admin"):
        system_prompt = (
            f"You are ASSET's AI teaching assistant working with {name}, a teacher.\n"
            "Help with lesson planning, classroom materials, rubrics, adapting "
            "content to a level, and giving feedback on student work. You are a "
            "colleague: do not quiz the teacher and do not track their 'level'.\n"
        )
    else:
        system_prompt = render(
            "tutor.persona",
            {
                "name": name,
                "level": level,
                "cefr": CEFR_GUIDE.get(level, CEFR_GUIDE["Intermediate"]),
                "voice": _LEVEL_VOICE.get(level, _LEVEL_VOICE["Intermediate"]),
            },
        )
        # Only state goals/interests the learner actually set. Hardcoded defaults
        # ("Professional English mastery", "General technology & business") were
        # being fed in every turn and hijacked unrelated conversations.
        if goals:
            system_prompt += f"Learner goals: '{goals}'\n"
        if interests:
            system_prompt += f"Learner interests: '{interests}'\n"

    system_prompt += render("tutor.rules", {})

    if memory_context:
        system_prompt += (
            "\nBackground notes about this learner (reference only — use them if "
            "directly relevant to the current message; never mention them "
            f"unprompted and never steer the conversation towards them): {memory_context}\n"
        )

    # The matched skill owns its own instructions, so a new capability is a
    # registry entry rather than a change to this function.
    if skill is not None and skill.prompt:
        system_prompt += skill.prompt
    return system_prompt


def memory_directive(
    *,
    weakest_skill: str | None,
    weakest_mastery: int | None,
    last_kind: str | None,
    kind: str | None = None,
) -> str | None:
    """A deterministic, memory-driven instruction block for structured turns.

    This is what makes the *next* game differ from the last one: the learner's
    weakest skill steers the content, and the previous activity's kind steers
    the format and angle, so two identical requests in a row produce visibly
    different exercises.
    """
    if weakest_skill is None and last_kind is None:
        return None
    parts: list[str] = []
    if weakest_skill:
        parts.append(
            f"Memory-driven direction: the learner's weakest skill right now is "
            f"'{weakest_skill}'"
            + (f" (mastery {weakest_mastery}/100)" if weakest_mastery is not None else "")
            + f". Build this {kind or 'activity'} primarily around that skill — target it "
            "directly at a level one small step above where they currently are."
        )
    if last_kind:
        parts.append(
            f"The last activity you generated was {last_kind}; make this one clearly "
            "different in format and angle so the practice stays fresh."
        )
    return "\n".join(parts)


def tutor_turn(
    *,
    prompt: str,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None = None,
    skill: Skill | None = None,
    role: str = "learner",
    directive: str | None = None,
    images: list[str] | None = None,
    render_prompt: PromptRenderer | None = None,
) -> tuple[AgentPayload, dict]:
    """Student-facing tutor reply (conversational turns + on-demand activities)."""
    system_prompt = _tutor_system_prompt(
        level=level,
        name=name,
        goals=goals,
        interests=interests,
        memory_context=memory_context,
        skill=skill,
        role=role,
        render_prompt=render_prompt,
    )
    if directive:
        system_prompt += f"\n{directive}\n"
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
        "skill": skill.name if skill else "quiz",
        "deterministic": False,
    }
    return payload, meta


def structured_turn(
    *,
    prompt: str,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None = None,
    skill: Skill | None = None,
    role: str = "learner",
    directive: str | None = None,
    render_prompt: PromptRenderer | None = None,
) -> tuple[AgentPayload, dict]:
    """Produce a structured activity, preferring a skill's deterministic handler.

    ``math_drill`` and friends answer instantly with no model call; anything
    without a handler falls back to the generative tutor path using that skill's
    own prompt. ``directive`` is the memory-driven instruction block (weakest
    skill / previous activity kind) forwarded to the generative path only.
    """
    skill = skill or skills.match(prompt)
    if skill is not None and skill.handler is not None:
        payload = skill.handler(SkillContext(text=prompt, level=level, name=name))
        return payload, {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "attempts": 1,
            "skill": skill.name,
            "deterministic": True,
        }
    return tutor_turn(
        prompt=prompt,
        level=level,
        name=name,
        goals=goals,
        interests=interests,
        memory_context=memory_context,
        skill=skill,
        role=role,
        directive=directive,
        render_prompt=render_prompt,
    )


def stream_tutor_reply(
    *,
    prompt: str,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None = None,
    role: str = "learner",
    images: list[str] | None = None,
    render_prompt: PromptRenderer | None = None,
) -> Iterator[str]:
    """Yield a plain-text conversational reply (no quiz JSON) for streaming."""
    system_prompt = _tutor_system_prompt(
        level=level,
        name=name,
        goals=goals,
        interests=interests,
        memory_context=memory_context,
        role=role,
        render_prompt=render_prompt,
    )
    system_prompt += (
        "Reply conversationally in markdown, as a person would. Adapt your length to "
        "the question: normally 2-4 sentences, but go longer when the learner is "
        "genuinely interested in a topic, tells a story, or asks for depth. Do not "
        "output JSON. If the learner explicitly asks for a quiz or a game, tell them "
        "to tap the practice button — but never push one unprompted."
    )
    if images:
        system_prompt += (
            "\n\nThe learner attached an image. Look at it carefully and react to "
            "what it actually shows: name what you see, then turn it into a "
            "speaking/writing moment — ask them to describe it in English, or "
            "correct and expand the description they wrote alongside it. Keep it "
            "level-appropriate and encouraging."
        )
    from app.agents.llm import stream as _stream

    yield from _stream(
        system_prompt,
        prompt,
        temperature=0.7,
        model=settings.tutor_model,
        disable_thinking=True,
        images=images,
    )


def image_tutor_reply(
    *,
    prompt: str,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None = None,
    role: str = "learner",
    images: list[str] | None = None,
    render_prompt: PromptRenderer | None = None,
) -> tuple[str, dict]:
    """Buffered conversational reply for a turn that carries an image.

    Falls back to a deterministic description-coach reply when the provider is
    unavailable, so the photo path never hard-fails in local/no-key setups.
    """
    system_prompt = _tutor_system_prompt(
        level=level,
        name=name,
        goals=goals,
        interests=interests,
        memory_context=memory_context,
        role=role,
        render_prompt=render_prompt,
    )
    system_prompt += (
        "\n\nThe learner attached an image. Look at it carefully and react to "
        "what it actually shows: name what you see, then turn it into a "
        "speaking/writing moment — ask them to describe it in English, or "
        "correct and expand the description they wrote alongside it. Keep it "
        "level-appropriate and encouraging."
    )
    from app.agents.llm import complete as _complete

    try:
        content, pt, ct = _complete(
            system_prompt,
            prompt,
            temperature=0.7,
            max_tokens=settings.stream_max_tokens,
            model=settings.tutor_model,
            disable_thinking=True,
            images=images,
        )
        return content, {
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "attempts": 1,
            "skill": "image",
            "deterministic": False,
        }
    except AgentError:
        return _photo_fallback_text(name), {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "attempts": 1,
            "skill": "image",
            "deterministic": True,
        }


def _photo_fallback_text(name: str) -> str:
    return (
        "I received the photo you attached.\n\n"
        "Let's work on it in two quick steps:\n"
        "1. **Describe** it in English — two or three sentences is perfect. "
        "What's happening? What stands out most?\n"
        "2. I'll check your description, polish the grammar, and teach you "
        "two or three better words for it.\n\n"
        "Type your description whenever you're ready."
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
    "structured_turn",
    "stream_tutor_reply",
    "image_tutor_reply",
    "memory_directive",
    "build_module",
    "wants_quiz",
    "wants_game",
    "PipelineOutcome",
    "settings",
]
