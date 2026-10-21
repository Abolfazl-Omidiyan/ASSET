"""Teacher lesson-planner: plan cards instead of hijacked quiz cards."""

from __future__ import annotations

import pytest

from app.agents import orchestrator
from app.schemas.agent import AgentPayload, LessonPlan, PlanProblem, PlanStage

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _plan() -> LessonPlan:
    return LessonPlan(
        title="Restaurant Language (A2)",
        description="Ordering meals politely",
        text_response="A complete 90-minute plan for ordering politely.",
        kind="lesson_plan",
        level="A2",
        duration_minutes=90,
        objectives=["Students can order a meal politely."],
        materials=["Handout: restaurant dialogues (with answer key)"],
        stages=[
            PlanStage(
                name="Warm-up",
                interaction="pairs",
                minutes=10,
                teacher_action="Elicit restaurant situations.",
                learner_activity="Brainstorm vocabulary.",
                instructions=["CCQ: Is 'Could I have…' polite?"],
            ),
            PlanStage(
                name="Presentation",
                interaction="whole class",
                minutes=25,
                teacher_action="Board the target phrases.",
                learner_activity="Notice polite forms.",
                instructions=["Comp check: Which one asks for the menu?"],
            ),
        ],
        board_plan=["Ordering politely: Could I have… / I'd like…"],
        assessment=["Exit task: order a meal with a partner."],
        anticipated_problems=[
            PlanProblem(problem="Projector fails", fallback="Board handouts printed."),
            PlanProblem(problem="Students already know the phrases", fallback="Fast Finishers: role-play complaint."),
        ],
        extension=["Menu design mini-project."],
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


BRIEF = (
    "subject: restaurant language, ordering meals, pertinent vocab- objectives: "
    "order a meal politely, asking for the menu- class time: 90 minutes, "
    "activities: pair and group work. proficiency level: A2"
)


async def test_resolve_skill_roles():
    # Teacher brief without the literal phrase -> lesson plan (marker count >= 2).
    assert orchestrator.resolve_skill(BRIEF, "teacher").kind == "lesson_plan"
    assert orchestrator.resolve_skill("give me a lesson plan about travel", "teacher").kind == "lesson_plan"
    assert orchestrator.resolve_skill("give me a lesson plan about travel", "learner").kind == "lesson_plan"

    # The same bare brief must NOT become a quiz hijack for teachers...
    assert orchestrator.resolve_skill(BRIEF, "teacher").kind != "mcq"
    # ...but an explicit activity ask still is one.
    assert orchestrator.resolve_skill("quiz me on restaurant words", "teacher").kind == "mcq"
    # Learner behaviour is unchanged: soft triggers still work.
    learner = orchestrator.resolve_skill(BRIEF.replace("objectives", "aims"), "learner")
    assert learner is not None and learner.kind == "mcq"
    # One planning marker is not enough to leave conversation mode.
    assert (
        orchestrator.resolve_skill("what is a lead-in stage?", "teacher") is None
    )


async def test_teacher_plan_turn_returns_and_remembers_plan(
    client, teacher_token, monkeypatch
):
    captured: dict = {}

    def fake_structured_turn(**kwargs):
        captured["skill"] = kwargs.get("skill")
        return _plan(), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "structured_turn", fake_structured_turn)

    res = await client.post(
        f"{API}/chat/messages",
        json={"text": "give me a lesson plan for restaurant language", "session_id": "plan-1"},
        headers=_auth(teacher_token),
    )
    assert res.status_code == 200
    reply = res.json()
    assert reply["plan"]["kind"] == "lesson_plan"
    assert reply["plan"]["duration_minutes"] == 90
    assert [s["name"] for s in reply["plan"]["stages"]][:2] == ["Warm-up", "Presentation"]
    assert reply["quiz"] is None
    assert captured["skill"].kind == "lesson_plan"

    # History reload rebuilds the plan card.
    res = await client.get(
        f"{API}/chat/sessions/plan-1/messages", headers=_auth(teacher_token)
    )
    agent_rows = [m for m in res.json() if m["sender"] == "ai"]
    assert agent_rows[-1]["kind"] == "lesson_plan"
    assert agent_rows[-1]["plan"]["title"] == "Restaurant Language (A2)"
    assert agent_rows[-1]["plan"]["board_plan"]


async def test_teacher_brief_without_literal_phrase_still_plans(
    client, teacher_token, monkeypatch
):
    def fake_structured_turn(**kwargs):
        return _plan(), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "structured_turn", fake_structured_turn)
    res = await client.post(
        f"{API}/chat/messages",
        json={"text": BRIEF, "session_id": "plan-2"},
        headers=_auth(teacher_token),
    )
    assert res.status_code == 200
    reply = res.json()
    assert reply["plan"]["kind"] == "lesson_plan"
    assert reply["plan"]["objectives"]


async def test_conversation_history_reaches_the_model(
    client, learner_token, monkeypatch
):
    """Regression for the turn-amnesia bug: follow-ups must see the chat."""
    captured: dict = {}

    def fake_tutor_turn(**kwargs):
        captured["history"] = kwargs.get("history")
        payload = AgentPayload(text_response="Sure — continuing the plan.")
        return payload, {"attempts": 1}

    monkeypatch.setattr(orchestrator, "tutor_turn", fake_tutor_turn)

    first = await client.post(
        f"{API}/chat/messages",
        json={"text": "help me with restaurant words", "session_id": "mem-1"},
        headers=_auth(learner_token),
    )
    assert first.status_code == 200

    second = await client.post(
        f"{API}/chat/messages",
        json={"text": "what about the rest?", "session_id": "mem-1"},
        headers=_auth(learner_token),
    )
    assert second.status_code == 200

    history = captured["history"]
    contents = [turn["content"] for turn in history]
    assert "help me with restaurant words" in " ".join(contents)
    assert "what about the rest?" not in " ".join(contents)  # current turn excluded
    assert all(t["role"] in ("user", "assistant") for t in history)


async def test_plan_history_carries_the_document(
    client, teacher_token, monkeypatch
):
    """A stored plan must reach the next turn as a document, not a title line."""
    def fake_plan_turn(**kwargs):
        return _plan(), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "structured_turn", fake_plan_turn)

    await client.post(
        f"{API}/chat/messages",
        json={"text": "give me a lesson plan for restaurant language", "session_id": "mem-plan"},
        headers=_auth(teacher_token),
    )

    captured: dict = {}

    def fake_tutor_turn(**kwargs):
        captured["history"] = kwargs.get("history")
        return AgentPayload(text_response="Here is the rest of your plan."), {
            "attempts": 1
        }

    monkeypatch.setattr(orchestrator, "tutor_turn", fake_tutor_turn)
    await client.post(
        f"{API}/chat/messages",
        json={"text": "what about the rest of it?", "session_id": "mem-plan"},
        headers=_auth(teacher_token),
    )

    joined = "\n".join(t["content"] for t in captured["history"])
    assert "Lesson plan — Restaurant Language (A2)" in joined
    assert "Warm-up" in joined  # stage detail, not just the summary line
    assert "Board plan" in joined


async def test_pasted_essay_is_accepted_and_history_stays_compact(
    client, teacher_token, monkeypatch
):
    """Figure 9 regression: teachers paste whole student essays for feedback.

    A 4073-character turn broke the old 4000-char body cap (HTTP 422, shown to
    the user as a useless "[object Object]" toast). It must be accepted — and
    later prompts must receive the essay compacted, not verbatim.
    """
    captured: dict = {}

    def fake_tutor_turn(**kwargs):
        captured["history"] = kwargs.get("history")
        return AgentPayload(text_response="Here is detailed feedback."), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "tutor_turn", fake_tutor_turn)

    essay = "The Clown Vs. the Crown In the battle between two fast food giants…" * 12
    res = await client.post(
        f"{API}/chat/messages",
        json={"text": essay, "session_id": "essay-paste-1"},
        headers=_auth(teacher_token),
    )
    assert res.status_code == 200, res.text

    # The NEXT turn's prompt history holds the essay compacted (the current
    # turn reaches the model in full; history only carries its gist).
    def second_turn(**kwargs):
        captured["history"] = kwargs.get("history")
        return AgentPayload(text_response="Follow-up feedback."), {"attempts": 1}

    monkeypatch.setattr(orchestrator, "tutor_turn", second_turn)
    res = await client.post(
        f"{API}/chat/messages",
        json={"text": "now rewrite the intro paragraph", "session_id": "essay-paste-1"},
        headers=_auth(teacher_token),
    )
    assert res.status_code == 200, res.text

    user_turns = [t for t in captured["history"] if t["role"] == "user"]
    assert user_turns, "the pasted essay must appear in the prompt's history"
    pasted = max(user_turns, key=lambda t: len(t["content"]))["content"]
    assert len(pasted) <= 2401  # compacted with the " …" marker
    assert pasted.endswith("…")
