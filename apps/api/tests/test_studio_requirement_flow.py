"""Phase 7B: requirement accumulation, routing and the exact user journey.

The confirmed production failure (reproduced in the real browser): once an
artifact existed, *every* later message was routed to the editor, which never
touched ``RequirementState``. The level, the requested format and the word
list were lost, and the only reply the editor could give was its
"That instruction did not change the artifact" clarification - so the exact
repeated prompt dead-ended twice and the requested game was never produced.

These tests pin the deterministic contract that replaces that behaviour.
"""

from __future__ import annotations

import json
import uuid

import pytest

from app.agents import orchestrator
from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.providers import AgentError
from app.agents.requirements import (
    RequirementState,
    decide_action,
    platform_notes,
    select_game_type,
)
from app.agents.verifier import VerificationResult
from app.db.session import SessionLocal
from app.games.game_specs import validate_game_content_for_type
from app.models.content import ContentModule
from app.models.studio_project import StudioProject
from app.schemas.agent import AgentPayload
from app.schemas.game import GameArtifactV2
from app.services import studio_job_service as jobs_service
from app.services import version_service

API = "/api/v1"
pytestmark = pytest.mark.anyio

WORDS = ["itinerary", "boarding pass", "luggage", "destination", "accommodation"]
DEFINITIONS = {
    "itinerary": "the planned route of a trip",
    "boarding pass": "the document that lets you board a plane",
    "luggage": "the bags you take on a trip",
    "destination": "the place you are travelling to",
    "accommodation": "a place to stay while travelling",
}

M4 = (
    "Do not ask clarifying questions. Generate the artifact now.\n\n"
    "Create a B1 English travel vocabulary game in a Duolingo-style flashcard format. "
    "Teach exactly these 5 travel words with short B1 definitions: "
    "itinerary, boarding pass, luggage, destination, accommodation.\n\n"
    "Game format: single HTML file, mobile-friendly, multiple-choice matching: "
    "show a word or definition and 3\u20134 answer options. Include a progress bar, "
    "score/XP, hearts or streak, and a replay button.\n\n"
    "Assessment/feedback: instant feedback \u2014 green for correct, red for incorrect \u2014 "
    "show the correct answer after a mistake, give a final score summary, and let "
    "the learner retry."
)

EXACT_JOURNEY = [
    "Create a beginner English flashcard set about 5 travel words with short "
    "definitions. Do not ask clarifying questions; generate the artifact now.",
    "lvl b1 and format like a Duolingo game app",
    "level B1 and content is learning English game",
    M4,
    M4,
]


# --- artifacts the stubbed pipeline returns ---------------------------------


def _flashcard_artifact() -> dict:
    return {
        "type": "flashcard",
        "title": "Travel words",
        "cards": [{"front": word, "back": DEFINITIONS[word]} for word in WORDS],
    }


def _game_artifact() -> dict:
    """One word per round with four definition options - the requested shape."""
    rounds = []
    for word in WORDS:
        distractors = [w for w in WORDS if w != word][:3]
        options = [word, *distractors]
        rounds.append(
            {
                "mechanic": "matching",
                "prompt": "What does %s mean?" % word,
                "interaction": {
                    "left_items": [{"id": "left", "text": word}],
                    "right_items": [
                        {"id": f"opt{i}", "text": DEFINITIONS[option]}
                        for i, option in enumerate(options)
                    ],
                },
                "evaluation": {
                    "correct_matches": {"left": f"opt{options.index(word)}"},
                    "points": 1,
                },
            }
        )
    return {
        "type": "game",
        "schema_version": 2,
        "game_type": "vocab.word_matching",
        "category": "vocabulary",
        "skill": "Vocabulary",
        "title": "Travel Vocabulary Challenge",
        "instructions": "Match each travel word to its meaning.",
        "rounds": rounds,
    }


def _outcome(artifact: dict, passed: bool = True) -> PipelineOutcome:
    payload = AgentPayload(
        title=artifact.get("title", "Generated"),
        text_response="Generated",
        questions=[],
        artifact=artifact,
    )
    return PipelineOutcome(
        payload=payload,
        plan=ModulePlan(title="Plan"),
        verification=VerificationResult(
            score=0.9 if passed else 0.2,
            passed=passed,
            issues=[],
            repaired=False,
            payload=payload,
        ),
        confidence=0.9 if passed else 0.2,
        status="verified" if passed else "needs_review",
        issues=[],
        steps=1,
    )


def _install_pipeline(monkeypatch, calls: list[dict]):
    """Stub the provider pipeline, honouring module_type and game contract."""

    def fake_build_module(**kwargs):
        calls.append(kwargs)
        if kwargs["module_type"] == "game":
            return _outcome(_game_artifact())
        if kwargs["module_type"] == "flashcard":
            return _outcome(_flashcard_artifact())
        return _outcome({"type": kwargs["module_type"], "title": "X"})

    monkeypatch.setattr(orchestrator, "build_module", fake_build_module)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _events(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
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


async def _create_project(client, token: str, title: str) -> dict:
    res = await client.post(
        f"{API}/studio/projects", headers=_headers(token), json={"title": title}
    )
    assert res.status_code == 201, res.text
    return res.json()


async def _send(client, token: str, project_id: int, text: str) -> list[tuple[str, dict]]:
    res = await client.post(
        f"{API}/studio/projects/{project_id}/stream",
        headers=_headers(token),
        json={"text": text, "idempotency_key": uuid.uuid4().hex[:16]},
    )
    assert res.status_code == 200, res.text
    return _events(res.text)


def _state(project_id: int) -> RequirementState:
    with SessionLocal() as db:
        row = db.get(StudioProject, project_id)
        return RequirementState.from_json(row.requirements_json)


# --- 1. Requirement state after each message (the required contract) --------


def test_exact_journey_state_after_every_message():
    """Every requirement of the acceptance journey survives all five messages."""
    state = RequirementState()
    seen: list[RequirementState] = []
    for message in EXACT_JOURNEY:
        state = state.merge(message)
        seen.append(RequirementState.from_json(state.to_json()))

    first, final = seen[0], seen[-1]
    # Message 1 is understood as a beginner flashcard set.
    assert first.artifact_type == "flashcard"
    assert first.item_count == 5
    assert first.language == "English"
    assert first.approved_defaults is True

    # B1 supplied later is retained and never replaced by the earlier default.
    assert final.level == "Intermediate"
    assert final.level_evidence == "B1"
    assert final.artifact_type == "game"

    # The full resolved contract (phase 7B section 3).
    assert final.language == "English"
    assert final.topic == "travel vocabulary"
    assert final.item_count == 5
    assert final.target_words == WORDS
    assert final.definitions_requested is True
    assert final.html_export_requested is True  # asked for, then answered honestly
    assert "duolingo_style" in final.presentation
    assert "mobile_friendly" in final.presentation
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
        assert mechanic in final.mechanics, mechanic
    assert final.is_ready() is True
    assert final.missing_essentials() == []


def test_topic_is_a_learning_domain_not_an_incidental_phrase():
    # "green for correct, red for incorrect" must not become the topic.
    state = RequirementState().merge(M4)
    assert state.topic == "travel vocabulary"


def test_incremental_edit_does_not_reset_the_item_count():
    state = RequirementState().merge(EXACT_JOURNEY[0])
    assert state.item_count == 5
    state = state.merge("Add one more travel word with a short definition.")
    assert state.item_count == 5  # "one more" is an edit, not a new target count


# --- 2. Deterministic routing ----------------------------------------------


def test_journey_routes_generate_generate_confirm_generate_confirm():
    """The exact five messages: rebuild on real changes, never on repeats."""
    state = RequirementState()
    module_type: str | None = None
    actions: list[str] = []

    for message in EXACT_JOURNEY:
        state = state.merge(message)
        action = decide_action(state, module_type=module_type, text=message)
        actions.append(action)
        if action == "generate":
            state.last_generated_fp = state.fingerprint()
            module_type = state.effective_type()

    assert actions == [
        "generate",  # message 1: no artifact yet
        "generate",  # message 2: flashcard -> game (and B1)
        "confirm",   # message 3: nothing new, already applied
        "generate",  # message 4: the five words are new content
        "confirm",   # message 5: exact repeat - no loop, no duplicate version
    ]


def test_repeated_prompt_never_enters_a_clarification_loop():
    state = RequirementState()
    for message in EXACT_JOURNEY:
        state = state.merge(message)
    state.last_generated_fp = state.fingerprint()

    for _ in range(3):
        assert (
            decide_action(state, module_type="game", text=EXACT_JOURNEY[4])
            == "confirm"
        )
        assert (
            decide_action(state, module_type="game", text=EXACT_JOURNEY[3])
            == "confirm"
        )


def test_small_edit_still_revisions_the_existing_artifact():
    state = RequirementState()
    for message in EXACT_JOURNEY:
        state = state.merge(message)
    state.last_generated_fp = state.fingerprint()

    assert (
        decide_action(
            state, module_type="game", text="Change the title to Trip words."
        )
        == "revise"
    )
    # An incremental content edit keeps the fingerprint (see count test) and is
    # applied through the editor instead of regenerating the whole artifact.
    assert decide_action(
        state,
        module_type="game",
        text="Add one more travel word with a short definition.",
    ) == "revise"


def test_explicit_type_change_regenerates():
    state = RequirementState().merge("Make a quiz about food")
    state.last_generated_fp = state.fingerprint()
    message = "Actually make it a reading instead"
    changed = state.merge(message)
    assert changed.effective_type() == "reading"
    assert decide_action(changed, module_type="quiz", text=message) == "generate"


def test_linked_project_without_a_baseline_revises_unless_type_changes():
    state = RequirementState().merge("Change the correct answer")
    # No recorded generation for this project: never rebuild on a small edit.
    assert state.last_generated_fp is None
    assert decide_action(state, module_type="quiz", text="Change the correct answer") == "revise"
    # ... but a clearly different requested format does rebuild it.
    message = "Build a flashcard app instead"
    changed = RequirementState().merge(message)
    assert decide_action(changed, module_type="quiz", text=message) == "generate"


# --- 3. Playable game selection and honest platform notes -------------------


def test_m2_exact_prompt_selects_five_round_word_matching_game():
    prompt = (
        "Create a simple B1 travel vocabulary matching game for my students. "
        "Include useful travel words and phrases, clear matching instructions, "
        "and 3 to 5 rounds with appropriate difficulty."
    )
    state = RequirementState().merge(prompt)
    assert state.effective_type() == "game"
    assert state.effective_level() == "Intermediate"
    assert state.level_evidence == "B1"
    assert state.topic == "travel vocabulary"
    assert state.item_count == 5
    assert "matching" in state.mechanics
    assert state.is_ready() is True
    assert select_game_type(state) == "vocab.word_matching"


def test_select_game_type_maps_vocabulary_games_to_word_matching():
    state = RequirementState()
    for message in EXACT_JOURNEY:
        state = state.merge(message)
    assert state.effective_type() == "game"
    assert select_game_type(state) == "vocab.word_matching"


def test_select_game_type_only_applies_to_games():
    flashcards = RequirementState().merge("Make flashcards about travel words")
    assert flashcards.effective_type() == "flashcard"
    assert select_game_type(flashcards) is None


def test_select_game_type_follows_explicit_mechanics():
    synonym = RequirementState().merge(
        "Make a game about synonyms with progress bar"
    )
    assert select_game_type(synonym) == "vocab.synonym_challenge"
    no_fit = RequirementState().merge("Make a game about famous scientists")
    # No vocabulary signal: fall back to the legacy path instead of forcing a
    # game contract that does not fit the content.
    assert select_game_type(no_fit) is None


def test_platform_notes_state_limits_instead_of_promise_them():
    state = RequirementState().merge(M4)
    notes = platform_notes(state)
    assert "standalone HTML file" in notes
    assert "hearts/streak" in notes
    assert platform_notes(RequirementState().merge("Make a quiz about food")) == ""


# --- 4. The exact five-message journey through the API ----------------------


async def test_exact_five_message_journey_in_one_project(
    client, teacher_token, monkeypatch
):
    calls: list[dict] = []
    _install_pipeline(monkeypatch, calls)

    project = await _create_project(client, teacher_token, "7B exact journey")
    project_id = project["id"]
    turn_events: list[list[tuple[str, dict]]] = []
    for message in EXACT_JOURNEY:
        turn_events.append(await _send(client, teacher_token, project_id, message))

    # 1-5: no clarification was ever asked; every turn reached a terminal state.
    for events in turn_events:
        names = [name for name, _ in events]
        assert "clarification" not in names, names
        assert "done" in names, names
        assert "stream_reconnect" not in names, names

    # Message 1 produced a flashcard artifact; message 2 rebuilt it as a game.
    assert "artifact" in [n for n, _ in turn_events[0]]
    assert "artifact" in [n for n, _ in turn_events[1]]
    # Message 3 confirmed without creating a version.
    assert "version" not in [n for n, _ in turn_events[2]]
    assert any(
        name == "delta" and "already applied" in payload.get("text", "")
        for name, payload in turn_events[2]
    )
    # Message 4 rebuilt with the word list; message 5 confirmed again.
    assert "version" in [n for n, _ in turn_events[3]]
    assert "version" not in [n for n, _ in turn_events[4]]

    with SessionLocal() as db:
        row = db.get(StudioProject, project_id)
        assert row.content_module_id is not None
        module = db.get(ContentModule, row.content_module_id)
        # The project keeps ONE module and its whole version history: three
        # versions (initial, game rebuild, word-list rebuild), not a new module.
        from app.services import version_service

        versions = version_service.list_versions(db, module.id)
        assert sorted(v.version_number for v in versions) == [1, 2, 3]
        assert module.module_type == "game"

        artifact = json.loads(module.artifact_json)
        assert artifact["type"] == "game"
        assert artifact["schema_version"] == 2
        assert len(artifact["rounds"]) == 5
        # The exact requested words and their definitions are in the artifact.
        blob = json.dumps(artifact).lower()
        for word in WORDS:
            assert word in blob, word
            assert DEFINITIONS[word].lower() in blob, word

        # Persisted requirement state after the journey.
        state = RequirementState.from_json(row.requirements_json)
        assert state.level == "Intermediate" and state.level_evidence == "B1"
        assert state.topic == "travel vocabulary"
        assert state.target_words == WORDS
        assert state.item_count == 5
        assert state.artifact_type == "game"
        assert state.html_export_requested is True
        assert state.last_generated_fp == state.fingerprint()

    # The pipeline received the playable contract and the pinned item count.
    game_calls = [c for c in calls if c["module_type"] == "game"]
    assert game_calls, calls
    for call in game_calls:
        assert call["game_type"] == "vocab.word_matching"
        assert call["item_count"] == 5
    assert calls[0]["module_type"] == "flashcard"
    assert calls[0]["game_type"] is None

    # The artifact the pipeline produced satisfies the real generation contract.
    validate_game_content_for_type(
        GameArtifactV2.model_validate(_game_artifact()), "vocab.word_matching"
    )

    res = await client.get(
        f"{API}/studio/projects/{project_id}/versions", headers=_headers(teacher_token)
    )
    assert res.status_code == 200, res.text
    assert sorted(row["version_number"] for row in res.json()) == [1, 2, 3]

    # Requirement state is observable for the owner after every message.
    res = await client.get(
        f"{API}/studio/projects/{project_id}", headers=_headers(teacher_token)
    )
    assert res.status_code == 200, res.text
    requirements = res.json()["requirements"]
    assert requirements["level_evidence"] == "B1"
    assert requirements["target_words"] == WORDS


async def test_no_turn_reasks_an_answered_question(
    client, teacher_token, monkeypatch
):
    """No previously answered clarification is repeated (acceptance items 3/5)."""
    calls: list[dict] = []
    _install_pipeline(monkeypatch, calls)
    project = await _create_project(client, teacher_token, "7B no repeat")
    project_id = project["id"]

    asked: list[str] = []
    for message in EXACT_JOURNEY:
        events = await _send(client, teacher_token, project_id, message)
        for name, payload in events:
            if name == "clarification":
                asked.append(str(payload.get("text", "")))

    assert asked == []
    # And the clarification counter never advanced past the first message.
    state = _state(project_id)
    assert state.clarification_rounds == 0
    assert state.approved_defaults is True


# --- 5. Provider failure followed by a successful retry ---------------------


async def test_provider_failure_is_durable_and_the_retry_succeeds(
    client, teacher_token, monkeypatch
):
    from app.agents.providers import AgentError

    calls: list[dict] = []
    failures = {"left": 1}

    def flaky_build_module(**kwargs):
        calls.append(kwargs)
        if failures["left"] > 0:
            failures["left"] -= 1
            raise AgentError(
                "LLM provider error: Error code: 503 - queue max_wait_ms limit reached"
            )
        if kwargs["module_type"] == "game":
            return _outcome(_game_artifact())
        return _outcome(_flashcard_artifact())

    monkeypatch.setattr(orchestrator, "build_module", flaky_build_module)

    project = await _create_project(client, teacher_token, "7B retry")
    project_id = project["id"]

    first = await _send(client, teacher_token, project_id, EXACT_JOURNEY[0])
    names = [name for name, _ in first]
    assert "artifact" not in names and "error" in names
    error_payload = [payload for name, payload in first if name == "error"]
    assert error_payload[-1]["code"] == "provider_capacity"
    # The failure is durable and understandable, not "stream cut off".
    assert "at capacity" in error_payload[-1]["detail"]

    with SessionLocal() as db:
        row = db.get(StudioProject, project_id)
        assert row.content_module_id is None  # nothing half-written
        # The requirements the user already supplied survive the failure.
        state_after = RequirementState.from_json(row.requirements_json)
        assert state_after.item_count == 5
        assert state_after.artifact_type == "flashcard"
        assert state_after.last_generated_fp is None  # so the retry regenerates

    # The user retries the same request: it generates, it does not re-ask.
    second = await _send(client, teacher_token, project_id, EXACT_JOURNEY[0])
    names2 = [name for name, _ in second]
    assert "artifact" in names2
    assert "clarification" not in names2
    assert "error" not in names2

    with SessionLocal() as db:
        row = db.get(StudioProject, project_id)
        assert row.content_module_id is not None
        assert RequirementState.from_json(row.requirements_json).last_generated_fp


# --- 6. Stream resume signals (server side) --------------------------------


async def test_stream_signals_reconnect_while_the_job_is_still_running(
    client, teacher_token, monkeypatch
):
    """A stream that stops early tells the browser where to resume."""
    monkeypatch.setattr(jobs_service, "start_job_thread", lambda job_id: None)
    monkeypatch.setattr(
        jobs_service,
        "iter_job_events",
        lambda job_id, after=0, timeout_seconds=None: iter(()),
    )

    project = await _create_project(client, teacher_token, "7B reconnect")
    res = await client.post(
        f"{API}/studio/projects/{project['id']}/stream",
        headers=_headers(teacher_token),
        json={"text": "Make a quiz about food", "idempotency_key": uuid.uuid4().hex[:16]},
    )
    assert res.status_code == 200, res.text
    events = _events(res.text)
    names = [name for name, _ in events]
    assert "done" not in names
    assert "stream_reconnect" in names
    reconnect = [payload for name, payload in events if name == "stream_reconnect"][0]
    assert reconnect["job_id"].startswith("sj_")
    # The header names the durable job before the first event.
    assert res.headers.get("x-studio-job-id") == reconnect["job_id"]


async def test_finished_stream_does_not_signal_reconnect(
    client, teacher_token, monkeypatch
):
    calls: list[dict] = []
    _install_pipeline(monkeypatch, calls)
    project = await _create_project(client, teacher_token, "7B terminal")
    events = await _send(client, teacher_token, project["id"], "Make a quiz about food")
    names = [name for name, _ in events]
    assert "done" in names
    assert "stream_reconnect" not in names
