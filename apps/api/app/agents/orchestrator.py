"""Agent orchestration.

Phase 4 grows this into a multi-agent pipeline (Planner → Generator → Verifier).
For now it provides a hardened, structured LLM call used by the tutor and the
teacher studio, replacing the single inline prompt from the old ``main.py``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.agents.providers import AgentError, get_client
from app.core.config import settings
from app.schemas.agent import AgentPayload
from app.services.grading import normalize_agent_payload

CEFR_GUIDE = {
    "Beginner": "CEFR A1-A2: simple everyday vocabulary, short sentences, friendly explanations.",
    "Intermediate": "CEFR B1-B2: business idioms, professional context, compound sentences.",
    "Advanced": "CEFR C1-C2: nuanced diplomatic language, complex syntax, native-level expressions.",
}

_JSON_FENCE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```")


def _extract_json(raw: str) -> dict[str, Any]:
    text = raw.strip()
    match = _JSON_FENCE.search(text)
    if match:
        text = match.group(1).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {"text_response": str(parsed)}
    except Exception:
        return {"text_response": raw, "questions": []}


def _chat(prompt: str, system_prompt: str) -> AgentPayload:
    """Single structured LLM call returning a normalized payload."""
    client = get_client()
    try:
        completion = client.chat.completions.create(
            model=settings.ai_model_name,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            temperature=0.6,
            max_tokens=1500,
        )
    except Exception as exc:  # network, auth, provider errors
        raise AgentError(f"LLM provider error: {exc}") from exc

    message = completion.choices[0].message
    content = getattr(message, "content", None) or ""
    if not content:
        content = getattr(message, "reasoning_content", None) or ""
    if not content:
        raise AgentError("The model returned an empty response.")

    return normalize_agent_payload(_extract_json(str(content)))


def tutor_turn(
    *,
    prompt: str,
    level: str,
    name: str,
    goals: str | None,
    interests: str | None,
    memory_context: str | None = None,
) -> AgentPayload:
    """Student-facing tutor reply (conversational turns + on-demand quizzes)."""
    system_prompt = (
        f"You are ASSET's AI Language Guide tutoring {name}.\n"
        f"Learner benchmark: {CEFR_GUIDE.get(level, 'CEFR B1')}\n"
        f"Learner goals: '{goals or 'Professional English mastery'}'\n"
        f"Learner interests: '{interests or 'General technology & business'}'\n"
    )
    if memory_context:
        system_prompt += f"Prior tutoring memory: {memory_context}\n"
    system_prompt += (
        "\nBEHAVIOR RULES:\n"
        f"1. CASUAL CHAT: greet {name} warmly; keep `questions` an empty list.\n"
        "2. GAMES & QUIZZES: when asked to play a game or be quizzed, produce exactly 3 "
        "multiple-choice questions. Each question MUST have id, question, options (4), "
        "answer (the exact option string) and explanation.\n"
        "3. Respond ONLY with strict JSON:\n"
        '{"text_response": "reply", "title": "...", "questions": []}'
    )
    return _chat(prompt, system_prompt)


def generate_module_content(
    *, prompt: str, level: str, module_type: str
) -> tuple[AgentPayload, float]:
    """Teacher-facing content generation. Returns the payload and a confidence score."""
    instruction = {
        "quiz": "a graded multiple-choice quiz (6 questions)",
        "game": "a gamified word challenge (5 questions)",
        "lesson": "a structured lesson (explanatory text plus 3 check questions)",
    }.get(module_type, "a learning activity")

    system_prompt = (
        "You are ASSET's Curriculum Generation agent.\n"
        f"Target benchmark: {CEFR_GUIDE.get(level, 'CEFR B1')}\n"
        f"Produce {instruction}.\n"
        "Return ONLY strict JSON with keys: title, description, "
        "text_response (the lesson/exam body, markdown allowed), questions[]. "
        "Each question needs: id, question, options (4 choices), answer (exact option "
        "text), explanation."
    )
    payload = _chat(prompt, system_prompt)
    return payload, _estimate_confidence(payload)


def _estimate_confidence(payload: AgentPayload) -> float:
    """Cheap heuristic verifier (Phase 4 replaces with a dedicated Verifier agent)."""
    if not payload.questions:
        return 0.5 if payload.text_response else 0.0
    well_formed = sum(
        1
        for q in payload.questions
        if q.answer and q.options and len(q.options) >= 2 and q.explanation
    )
    ratio = well_formed / len(payload.questions)
    return round(min(0.99, 0.6 + 0.39 * ratio), 2)
