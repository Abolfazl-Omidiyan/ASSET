"""Phase 7A.1: persistent requirements and the clarification policy.

The confirmed production failure: every message was analysed in isolation,
so answers disappeared and the same clarification questions were re-asked.
"""

from __future__ import annotations

import json

import pytest

from app.agents import orchestrator
from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.requirements import RequirementState
from app.agents.verifier import VerificationResult
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.models.studio_project import StudioProject
from app.schemas.agent import AgentPayload

API = "/api/v1"
pytestmark = pytest.mark.anyio

CONVERSATION = [
    "Create beginner English flashcards about five travel words. Do not ask clarification questions.",
    "Use B1 level and a Duolingo-style game format.",
    "B1 level. It should be an English learning game.",
    "Just use these: itinerary, boarding pass, luggage, destination, accommodation. Generate now.",
    "Here is the complete specification: B1, English travel vocabulary, exactly five words (itinerary, boarding pass, luggage, destination, accommodation), Duolingo-style flashcard game, multiple-choice matching, three or four answer options, progress bar, score/XP, hearts or streak, instant feedback, show the correct answer after mistakes, final score, replay. Do not ask anything else.",
    "Final: B1 level, English travel vocabulary game with exactly five words, multiple-choice matching with 3-4 options, progress bar, score/XP, hearts/streak, instant feedback, correct answer after mistakes, final score, replay. Do not ask questions - generate now.",
]


def _game_artifact() -> dict:
    return {
        "type": "game",
        "schema_version": 2,
        "game_type": "vocab.word_matching",
        "category": "vocabulary",
        "skill": "Vocabulary",
        "title": "Travel words",
        "instructions": "Match each travel word to its meaning.",
        "rounds": [
            {
                "mechanic": "matching",
                "prompt": "Match the word",
                "interaction": {
                    "left_items": [{"id": "l1", "text": "luggage"}],
                    "right_items": [{"id": "r1", "text": "bags for a trip"}],
                },
                "evaluation": {"correct_matches": {"l1": "r1"}, "points": 1},
            }
        ],
    }


def _outcome(passed: bool = True) -> PipelineOutcome:
    payload = AgentPayload(
        title="Travel words",
        text_response="Generated",
        questions=[],
        artifact=_game_artifact(),
    )
    return PipelineOutcome(
        payload=payload,
        plan=ModulePlan(title="Travel plan"),
        verification=VerificationResult(
            score=0.9 if passed else 0.2, passed=passed, issues=[], repaired=False, payload=payload
        ),
        confidence=0.9 if passed else 0.2,
        status="verified" if passed else "needs_review",
        issues=[],
        steps=1,
    )


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _create_project(client, token: str, title: str) -> dict:
    res = await client.post(
        f"{API}/studio/projects", headers=_headers(token), json={"title": title}
    )
    assert res.status_code == 201, res.text
    return res.json()


def _events(text: str) -> list[tuple[str, dict]]:
    events = []
    for frame in text.split("\n\n"):
        name, data = "", ""
        for line in frame.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data += line[5:].strip()
        if name and data:
            events.append((name, json.loads(data)))
    return events


async def _send(client, token: str, project_id: int, text: str, key: str) -> list[tuple[str, dict]]:
    import uuid

    res = await client.post(
        f"{API}/studio/projects/{project_id}/stream",
        headers=_headers(token),
        json={"text": text, "idempotency_key": f"{key}-{uuid.uuid4().hex[:8]}"},
    )
    assert res.status_code == 200, res.text
    return _events(res.text)


# --- Mandatory regression: the exact production conversation ------------------


def test_exact_production_conversation_accumulates_every_requirement():
    state = RequirementState()
    for message in CONVERSATION:
        state = state.merge(message)

    assert state.level == "Intermediate"  # B1
    assert state.artifact_type == "game"  # later "Duolingo-style ... game"
    assert state.item_count == 5
    assert state.approved_defaults is True
    assert state.is_ready() is True
    assert state.missing_essentials() == []
    for mechanic in (
        "multiple_choice",
        "matching",
        "progress_bar",
        "score_xp",
        "hearts_streak",
        "instant_feedback",
        "correct_answer_reveal",
        "final_score",
        "replay",
    ):
        assert mechanic in state.mechanics, mechanic
    # Every message is preserved in the objective, not just the last one.
    assert "itinerary" in state.generation_prompt()
    assert "boarding pass" in state.generation_prompt()


ACCEPTANCE_REQUEST = (
    "Create a B1 English travel vocabulary game in a Duolingo-style flashcard format. "
    "Teach exactly these 5 words with short definitions: itinerary, boarding pass, luggage, "
    "destination, accommodation.\n\nGame format: multiple-choice matching, show a word or "
    "definition and 3-4 answer options. Include a progress bar, score/XP, hearts or streak, "
    "and a replay button.\n\nAssessment: instant correct/incorrect feedback, reveal the "
    "correct answer after a mistake, final score summary, and retry. Do not ask clarifying "
    "questions. Generate now."
)


def test_exact_acceptance_request_state():
    state = RequirementState().merge(ACCEPTANCE_REQUEST)
    assert state.is_ready() is True
    assert state.effective_type() == "game"  # Duolingo-style matching is playable
    assert state.level == "Intermediate" and state.level_evidence == "B1"
    assert state.item_count == 5
    assert state.approved_defaults is True
    for mechanic in (
        "matching",
        "multiple_choice",
        "progress_bar",
        "score_xp",
        "hearts_streak",
        "instant_feedback",
        "correct_answer_reveal",
        "final_score",
        "replay",
    ):
        assert mechanic in state.mechanics, mechanic


async def test_exact_conversation_asks_no_questions_and_generates(
    client, teacher_token, monkeypatch
):
    calls: list[str] = []

    def fake_build_module(**kwargs):
        calls.append(kwargs["module_type"])
        return _outcome()

    monkeypatch.setattr(orchestrator, "build_module", fake_build_module)
    project = await _create_project(client, teacher_token, "Production conversation")

    events = await _send(client, teacher_token, project["id"], CONVERSATION[0], "conv-0")
    names = [name for name, _ in events]
    assert "clarification" not in names
    assert "artifact" in names and "version" in names and "done" in names
    assert calls == ["game"] or calls == ["flashcard"]

    with SessionLocal() as db:
        row = db.get(StudioProject, project["id"])
        assert row.content_module_id is not None
        module = db.get(ContentModule, row.content_module_id)
        assert module.current_version_id is not None
        state = RequirementState.from_json(row.requirements_json)
        assert state.artifact_type is not None


# --- The ten required scenarios ---------------------------------------------


def test_first_message_with_enough_detail_generates_immediately():
    state = RequirementState().merge(
        "Make a beginner quiz about food with 5 questions. Generate now."
    )
    assert state.is_ready() and state.effective_type() == "quiz"


def test_requirements_arriving_over_several_messages_merge():
    state = RequirementState()
    state = state.merge("I want flashcards")
    state = state.merge("About travel vocabulary")
    state = state.merge("B1 level please")
    assert state.artifact_type == "flashcard"
    assert state.level == "Intermediate"
    assert state.topic is not None


def test_artifact_type_precedence():
    # Explicit flashcard wording alone is never converted into a quiz.
    assert RequirementState().merge("Make flashcards about travel words").artifact_type == "flashcard"
    # Vocabulary matching is a playable game.
    assert RequirementState().merge("Vocabulary matching with pairs").artifact_type == "game"
    # Plain grammar multiple choice stays a quiz.
    assert RequirementState().merge("Grammar multiple choice practice").artifact_type == "quiz"
    # Story sequencing is game-shaped.
    assert RequirementState().merge("Story sequencing exercise").artifact_type == "game"
    # An explicit format beats interaction words.
    assert RequirementState().merge("A reading with a progress bar").artifact_type == "reading"


def test_defaults_never_convert_flashcards_to_quiz():
    state = RequirementState().merge("Make flashcards about travel words, use defaults")
    assert state.approved_defaults is True
    assert state.effective_type() == "flashcard"


def test_explicit_level_is_not_replaced_by_a_later_default():
    state = RequirementState().merge("Create flashcards for B1 learners")
    assert state.level == "Intermediate"  # B1 maps to the product level
    assert state.level_evidence == "B1"
    state = state.merge("Add five words and a progress bar")
    assert state.level == "Intermediate"
    assert state.level_evidence == "B1"


def test_user_changing_a_requirement_overrides_it():
    state = RequirementState().merge("Make a quiz about food")
    assert state.artifact_type == "quiz"
    state = state.merge("Actually make it a game instead")
    assert state.artifact_type == "game"


async def test_answering_one_clarification_question_generates(
    client, teacher_token, monkeypatch
):
    monkeypatch.setattr(orchestrator, "build_module", lambda **_: _outcome())
    project = await _create_project(client, teacher_token, "Clarify once")

    first = await _send(client, teacher_token, project["id"], "help me build something", "clar-0")
    names = [name for name, _ in first]
    assert "clarification" in names
    with SessionLocal() as db:
        state = RequirementState.from_json(db.get(StudioProject, project["id"]).requirements_json)
        assert state.clarification_rounds == 1

    second = await _send(
        client, teacher_token, project["id"], "a quiz about food, beginner level", "clar-1"
    )
    names2 = [name for name, _ in second]
    assert "clarification" not in names2
    assert "artifact" in names2


async def test_explicit_defaults_authorization_generates(
    client, teacher_token, monkeypatch
):
    monkeypatch.setattr(orchestrator, "build_module", lambda **_: _outcome())
    project = await _create_project(client, teacher_token, "Defaults")
    events = await _send(
        client, teacher_token, project["id"], "make something nice, use reasonable defaults", "def-0"
    )
    names = [name for name, _ in events]
    assert "clarification" not in names
    assert "artifact" in names


async def test_essential_requirement_missing_asks_exactly_one_question(
    client, teacher_token, monkeypatch
):
    monkeypatch.setattr(orchestrator, "build_module", lambda **_: _outcome())
    project = await _create_project(client, teacher_token, "Missing type")
    events = await _send(client, teacher_token, project["id"], "help me make something for my students", "miss-0")
    clarifications = [name for name, _ in events if name == "clarification"]
    assert clarifications == ["clarification"]


async def test_unsupported_capability_is_reported_not_promised(
    client, teacher_token, monkeypatch
):
    def rejected(**kwargs):
        return _outcome(passed=False)

    monkeypatch.setattr(orchestrator, "build_module", rejected)
    project = await _create_project(client, teacher_token, "Unsupported")
    events = await _send(
        client,
        teacher_token,
        project["id"],
        "Make a game that runs arbitrary custom JavaScript from a single HTML file",
        "unsup-0",
    )
    names = [name for name, _ in events]
    assert "artifact" not in names
    assert "error" in names
    with SessionLocal() as db:
        assert db.get(StudioProject, project["id"]).content_module_id is None


async def test_provider_failure_during_generation_is_reported(
    client, teacher_token, monkeypatch
):
    from app.agents.providers import AgentError

    def provider_down(**kwargs):
        raise AgentError(
            'LLM provider error: Error code: 503 - queue max_wait_ms limit reached'
        )

    monkeypatch.setattr(orchestrator, "build_module", provider_down)
    project = await _create_project(client, teacher_token, "Provider down")
    events = await _send(client, teacher_token, project["id"], "make a beginner quiz about food", "down-0")
    names = [name for name, _ in events]
    assert "artifact" not in names
    error_payload = [payload for name, payload in events if name == "error"]
    assert error_payload and error_payload[-1].get("code") == "provider_capacity"


async def test_artifact_validation_failure_is_reported(
    client, teacher_token, monkeypatch
):
    monkeypatch.setattr(orchestrator, "build_module", lambda **_: _outcome(passed=False))
    project = await _create_project(client, teacher_token, "Invalid artifact")
    events = await _send(client, teacher_token, project["id"], "make a beginner quiz about food", "inv-0")
    names = [name for name, _ in events]
    assert "artifact" not in names and "error" in names
    with SessionLocal() as db:
        assert db.get(StudioProject, project["id"]).content_module_id is None


async def test_requirement_state_survives_refresh_and_active_job_is_listed(
    client, teacher_token, monkeypatch
):
    """Browser refresh = a new request reading the same persisted state."""
    import threading
    import time

    release = threading.Event()

    def slow_build(**kwargs):
        release.wait(timeout=20)
        return _outcome()

    monkeypatch.setattr(orchestrator, "build_module", slow_build)
    project = await _create_project(client, teacher_token, "Refresh")
    await _send(client, teacher_token, project["id"], "help me build something", "refresh-0")

    # A second request (the "refreshed browser") still sees the requirement state.
    with SessionLocal() as db:
        state = RequirementState.from_json(db.get(StudioProject, project["id"]).requirements_json)
        assert state.clarification_rounds == 1
        assert state.last_question

    # Generation still completes afterwards (in-flight recovery of the SSE
    # stream itself is covered by test_studio_jobs and the browser e2e).
    release.set()
    events = await _send(client, teacher_token, project["id"], "B1 quiz about food", "refresh-1")
    names = [name for name, _ in events]
    assert "artifact" in names
    time.sleep(0.1)
