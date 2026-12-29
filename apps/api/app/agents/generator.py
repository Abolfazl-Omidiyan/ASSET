"""Generator agent.

Produces the module body + questions grounded in the Planner's plan. Output is
normalized into an :class:`AgentPayload` so downstream code deals with one shape.
"""

from __future__ import annotations

import json

from app.agents.llm import LLMResult, complete_json
from app.agents.planner import ModulePlan, cefr_hint
from app.games.game_specs import generation_guidance
from app.schemas.agent import AgentPayload
from app.services.grading import normalize_agent_payload

_INSTRUCTION = {
    "quiz": "a graded multiple-choice quiz",
    "game": "a gamified word challenge",
    "lesson": "a structured lesson (explanatory text plus check questions)",
    "reading": "a level-matched reading passage followed by comprehension questions",
    "flashcard": "a set of flashcards: each question is a FRONT (term/phrase) and "
    "each answer is the BACK (definition/example). No multiple-choice options — "
    "the learner flips the card to reveal the answer.",
    "mini_app": "an interactive mini-app: a self-contained learning activity with a "
    "visual (graph, chart, or diagram), a vocabulary bank, a task prompt for the "
    "learner, and a model answer with feedback criteria. No MCQ questions — the "
    "module IS the app.",
}

_SYSTEM = (
    "You are ASSET's Curriculum Generator agent.\n"
    "You write a single learning module from a plan. "
    "Return ONLY strict JSON with keys: title, description, "
    "text_response (the lesson/exam body; markdown allowed), questions[], "
    "and artifact (a structured object whose 'type' matches the requested "
    "module type: mini_app, flashcard, game, quiz, or exam). "
    "Example artifact for flashcard: {\"type\":\"flashcard\",\"title\":\"...\",\"cards\":[{\"front\":\"term\",\"back\":\"def\"}]}. "
    "Example artifact for a typed game (schema_version 2 — include ONLY these keys, "
    "no rules/scoring/completion keys): {\"type\":\"game\",\"schema_version\":2,"
    "\"game_type\":\"vocab.word_matching\",\"category\":\"vocabulary\",\"skill\":\"Vocabulary\","
    "\"title\":\"...\",\"instructions\":\"...\",\"rounds\":[{\"mechanic\":\"matching\","
    "\"prompt\":\"...\",\"interaction\":{\"left_items\":[{\"id\":\"l1\",\"text\":\"...\"}],"
    "\"right_items\":[{\"id\":\"r1\",\"text\":\"...\"}]},"
    "\"evaluation\":{\"correct_matches\":{\"l1\":\"r1\"},\"points\":1}}]}. "
    "Each question needs: id, question, options (4 choices), answer (the EXACT "
    "text of one option), explanation, and skill (copy one of the plan skills). "
    "For flashcard modules: question = the FRONT (term/phrase), answer = the BACK "
    "(definition or example sentence), options = [] (empty), and explanation = an "
    "optional usage example. Do NOT invent multiple-choice options for flashcards. "
    "For mini_app modules: questions = [] (empty). text_response must contain, in "
    "this order: (1) a markdown heading '## Task' with the learner's task prompt, "
    "(2) a markdown heading '## Visual' with a JSON code block describing the "
    "graph/chart/diagram (keys: type, title, data as an array of {label, value} "
    "pairs, x_axis, y_axis), (3) a markdown heading '## Vocabulary' with a "
    "bulleted list of 8-12 key terms with brief definitions, (4) a markdown "
    "heading '## Model Answer' with a sample response, (5) a markdown heading "
    "'## Feedback Criteria' with a bulleted rubric the teacher can use to grade."
)


def generate(
    *,
    plan: ModulePlan,
    prompt: str,
    level: str,
    module_type: str,
    game_type: str | None = None,
    item_count: int | None = None,
    extra_guidance: str | None = None,
) -> tuple[AgentPayload, LLMResult]:
    """Generate a module payload from a plan."""
    plan_json = json.dumps(plan.model_dump(), ensure_ascii=False)
    task = _INSTRUCTION.get(module_type, "a learning activity")
    if module_type == "game" and game_type:
        opening = f"Produce {task} using the selected mini-game contract below.\n"
    elif item_count:
        # The user pinned an item count ("5 travel words"): honour it exactly
        # instead of the planner's default question count.
        unit = {"flashcard": "cards", "game": "rounds"}.get(module_type, "questions")
        opening = f"Produce {task} with exactly {item_count} {unit}.\n"
    else:
        opening = f"Produce {task} with exactly {plan.question_count} questions.\n"
    typed_game = module_type == "game" and bool(game_type)
    user_prompt = (
        opening
        + f"Target benchmark: {cefr_hint(level)}\n"
        + f"Approved plan: {plan_json}\n"
        + f"Original teacher request: {prompt}\n"
    )
    if module_type == "game" and game_type:
        user_prompt += generation_guidance(game_type, item_count)
        # Typed games live in artifact.rounds. Quiz-style questions only burn
        # completion budget and risk truncating the round list (especially a
        # 5-round matching game).
        user_prompt += (
            "\nFor this typed game, return questions as an empty list ([]); "
            "do not write quiz questions. Keep text_response to one short "
            "learner-facing sentence. Put every round inside artifact.rounds.\n"
        )
    if extra_guidance:
        user_prompt += f"\nA previous attempt was rejected. Fix these issues: {extra_guidance}\n"

    result = complete_json(
        _SYSTEM,
        user_prompt,
        surface="studio",
        temperature=0.6,
        max_tokens=4000 if typed_game else 2000,
    )
    payload = normalize_agent_payload(result.data)

    # Backfill a title/skill if the model omitted them.
    if not payload.title or payload.title == "Interactive Practice":
        payload.title = plan.title
    if not payload.questions and plan.objectives:
        payload.text_response = payload.text_response or "\n".join(
            f"- {objective}" for objective in plan.objectives
        )
    return payload, result
