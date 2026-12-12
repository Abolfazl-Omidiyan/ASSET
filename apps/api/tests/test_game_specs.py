"""Phase 2B.1: the first six playable game specs."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.agents import generator as generator_module
from app.agents import orchestrator, planner, verifier
from app.agents.llm import LLMResult
from app.agents.planner import ModulePlan
from app.agents.verifier import VerificationResult
from app.db.session import SessionLocal
from app.games.catalogue import CATALOGUE_BY_ID
from app.games.contracts import EVALUATION_STRATEGIES, RENDERERS
from app.games.game_specs import (
    PLAYABLE_GAME_SPECS,
    generation_guidance,
    validate_game_content_for_type,
)
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.schemas.game import GameArtifactV2
from app.services import (
    content_service,
    game_service,
    publication_snapshot,
    publishing_service,
    version_service,
)
from app.services.artifact_projection import learner_safe_artifact

API = "/api/v1"


def _round(mechanic: str, index: int) -> dict:
    if mechanic == "choice":
        return {
            "mechanic": "choice",
            "prompt": f"Round {index}",
            "interaction": {
                "options": [
                    {"id": "a", "text": f"Right {index}"},
                    {"id": "b", "text": f"Wrong {index}"},
                ],
                "multi_select": False,
            },
            "evaluation": {"correct_option_ids": ["a"], "points": 1},
        }
    if mechanic == "text_entry":
        return {
            "mechanic": "text_entry",
            "prompt": f"She ___ to school {index}.",
            "interaction": {"placeholder": "missing word", "max_length": 100},
            "evaluation": {"accepted_answers": ["went", "goes"], "points": 1},
        }
    if mechanic == "ordering":
        return {
            "mechanic": "ordering",
            "prompt": f"Arrange {index}",
            "interaction": {
                "items": [
                    {"id": "1", "text": "She"},
                    {"id": "2", "text": "reads"},
                    {"id": "3", "text": "books"},
                ]
            },
            "evaluation": {"correct_order": ["1", "2", "3"], "points": 1},
        }
    if mechanic == "matching":
        return {
            "mechanic": "matching",
            "prompt": f"Match {index}",
            "interaction": {
                "left_items": [
                    {"id": "l1", "text": f"Word {index}"},
                    {"id": "l2", "text": f"Other {index}"},
                ],
                "right_items": [
                    {"id": "r1", "text": f"Meaning {index}"},
                    {"id": "r2", "text": f"Other meaning {index}"},
                ],
            },
            "evaluation": {
                "correct_matches": {"l1": "r1", "l2": "r2"},
                "points": 1,
            },
        }
    raise AssertionError(mechanic)


def _artifact(spec) -> GameArtifactV2:
    entry = CATALOGUE_BY_ID[spec.id]
    rounds = [_round(spec.mechanic, index) for index in range(spec.rounds_min)]
    if spec.id == "grammar.true_or_false":
        for round_ in rounds:
            round_["interaction"]["options"] = [
                {"id": "a", "text": "True"},
                {"id": "b", "text": "False"},
            ]
            round_["evaluation"]["correct_option_ids"] = ["a"]
    instructions = (
        "Read this short passage before answering.\n\n"
        "Mina walked to the market and bought two apples. "
        "She gave one to her brother."
        if spec.id == "reading.reading_comprehension_quiz"
        else "Complete the rounds."
    )
    return GameArtifactV2.model_validate(
        {
            "type": "game",
            "schema_version": 2,
            "game_type": spec.id,
            "category": entry.category,
            "skill": entry.primary_skill,
            "title": entry.name,
            "instructions": instructions,
            "rounds": rounds,
        }
    )


def _correct_answer(mechanic: str):
    return {
        "choice": "a",
        "text_entry": "went",
        "ordering": ["1", "2", "3"],
        "matching": {"l1": "r1", "l2": "r2"},
    }[mechanic]


@pytest.mark.parametrize("game_type", tuple(PLAYABLE_GAME_SPECS))
def test_six_playable_specs_reference_implemented_mechanics(game_type):
    spec = PLAYABLE_GAME_SPECS[game_type]
    entry = CATALOGUE_BY_ID[game_type]
    assert entry.base_mechanic == spec.mechanic
    assert RENDERERS[entry.renderer_id].status == "implemented"
    assert EVALUATION_STRATEGIES[entry.evaluation_strategy_id].status == "implemented"


@pytest.mark.parametrize("game_type", tuple(PLAYABLE_GAME_SPECS))
def test_valid_artifact_for_each_playable_game(game_type):
    spec = PLAYABLE_GAME_SPECS[game_type]
    artifact = _artifact(spec)
    validate_game_content_for_type(artifact, game_type)
    publication_snapshot.validate_artifact_for_module(
        "game", artifact.model_dump()
    )

    loaded = game_service.LoadedGameRound(
        round_index=0,
        total_rounds=len(artifact.rounds),
        typed_round=artifact.rounds[0],
        game_type=game_type,
    )
    result = game_service.evaluate_answer(loaded, _correct_answer(spec.mechanic))
    assert result.is_correct is True
    assert result.points_awarded == 1

    wrong = game_service.evaluate_answer(
        loaded,
        {"choice": "b", "text_entry": "wrong", "ordering": ["3", "2", "1"], "matching": {"l1": "r2", "l2": "r1"}}[
            spec.mechanic
        ],
    )
    assert wrong.is_correct is False
    assert wrong.points_awarded == 0

    safe = learner_safe_artifact(artifact.model_dump(), "game")
    assert "evaluation" not in json.dumps(safe)


def test_incompatible_mechanic_is_rejected():
    spec = PLAYABLE_GAME_SPECS["vocab.word_matching"]
    artifact = GameArtifactV2.model_validate(
        {
            "type": "game",
            "schema_version": 2,
            "game_type": spec.id,
            "category": "vocabulary",
            "skill": "Vocabulary",
            "title": "Wrong mechanic",
            "rounds": [_round("choice", 0) for _ in range(spec.rounds_min)],
        }
    )
    with pytest.raises(ValueError, match="matching mechanic"):
        validate_game_content_for_type(artifact, spec.id)


def test_invalid_answer_reference_is_rejected():
    with pytest.raises(ValidationError):
        GameArtifactV2.model_validate(
            {
                "type": "game",
                "schema_version": 2,
                "game_type": "vocab.odd_one_out",
                "category": "vocabulary",
                "skill": "Vocabulary",
                "title": "Bad key",
                "rounds": [
                    {
                        "mechanic": "choice",
                        "prompt": "Pick",
                        "interaction": {
                            "options": [{"id": "a", "text": "A"}],
                            "multi_select": False,
                        },
                        "evaluation": {
                            "correct_option_ids": ["missing"],
                            "points": 1,
                        },
                    }
                ],
            }
        )


def test_missing_evaluation_is_rejected():
    with pytest.raises(ValidationError):
        GameArtifactV2.model_validate(
            {
                "type": "game",
                "schema_version": 2,
                "game_type": "grammar.fill_in_the_blanks",
                "category": "grammar",
                "skill": "Grammar",
                "title": "No evaluation",
                "rounds": [
                    {
                        "mechanic": "text_entry",
                        "prompt": "She ___.",
                        "interaction": {"max_length": 50},
                    }
                ],
            }
        )


def test_generator_prompt_includes_selected_game_contract(monkeypatch):
    captured: dict[str, str] = {}

    def fake_complete_json(system, user, **kwargs):
        captured["user"] = user
        return LLMResult(
            data={
                "title": "Typed game",
                "text_response": "body",
                "questions": [],
                "artifact": {"type": "game"},
            }
        )

    monkeypatch.setattr(generator_module, "complete_json", fake_complete_json)
    generator_module.generate(
        plan=ModulePlan(title="Plan", question_count=3),
        prompt="Make a matching game",
        level="Intermediate",
        module_type="game",
        game_type="vocab.word_matching",
    )
    assert "MINI-GAME CONTRACT" in captured["user"]
    assert "vocab.word_matching" in captured["user"]
    assert "must be matching" in captured["user"]
    assert "exactly 3 questions" not in captured["user"]


def test_generation_guidance_is_game_specific():
    guidance = generation_guidance("vocab.word_matching")
    assert "Word Matching" in guidance
    assert "vocab.word_matching" in guidance
    assert "matching" in guidance
    assert "evaluation" in guidance


@pytest.mark.parametrize("game_type", tuple(PLAYABLE_GAME_SPECS))
def test_verifier_accepts_selected_typed_game_without_module_questions(game_type):
    artifact = _artifact(PLAYABLE_GAME_SPECS[game_type])
    payload = AgentPayload(
        title="Typed game",
        text_response="body",
        questions=[],
        artifact=artifact.model_dump(),
    )
    result = verifier.verify(
        payload=payload,
        level="Intermediate",
        module_type="game",
        game_type=game_type,
    )
    assert result.passed is True
    assert not any(
        issue.severity == "error" and "game artifact" in issue.message.lower()
        for issue in result.issues
    )


def test_verifier_rejects_game_type_mechanic_mismatch():
    artifact = _artifact(PLAYABLE_GAME_SPECS["vocab.word_matching"])
    payload = AgentPayload(
        title="Wrong game",
        text_response="body",
        questions=[],
        artifact=artifact.model_dump(),
    )
    result = verifier.verify(
        payload=payload,
        level="Intermediate",
        module_type="game",
        game_type="vocab.odd_one_out",
    )
    assert result.passed is False
    assert any(
        issue.severity == "error" and "game artifact" in issue.message.lower()
        for issue in result.issues
    )


def test_unsupported_game_type_is_rejected():
    artifact = _artifact(PLAYABLE_GAME_SPECS["vocab.odd_one_out"])
    with pytest.raises(ValueError, match="not supported"):
        validate_game_content_for_type(artifact, "vocab.not_a_real_game")


def _pipeline_outcome(artifact: GameArtifactV2):
    payload = AgentPayload(
        title="Typed game",
        text_response="body",
        questions=[],
        artifact=artifact.model_dump(),
    )
    return orchestrator.PipelineOutcome(
        payload=payload,
        plan=ModulePlan(title="Typed game"),
        verification=VerificationResult(
            score=0.9, passed=True, issues=[], repaired=False, payload=payload
        ),
        confidence=0.9,
        status="verified",
        issues=[],
        steps=1,
    )


@pytest.mark.anyio
@pytest.mark.parametrize("game_type", tuple(PLAYABLE_GAME_SPECS))
async def test_synchronous_generation_passes_supported_game_id(
    client, teacher_token, monkeypatch, game_type
):
    captured: dict = {}

    def fake_build_module(**kwargs):
        captured.update(kwargs)
        return _pipeline_outcome(_artifact(PLAYABLE_GAME_SPECS[game_type]))

    monkeypatch.setattr(orchestrator, "build_module", fake_build_module)
    res = await client.post(
        f"{API}/content/generate",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={
            "prompt": f"Make {game_type}",
            "module_type": "game",
            "level": "Intermediate",
            "game_type": game_type,
        },
    )
    assert res.status_code == 201, res.text
    assert captured["game_type"] == game_type
    assert res.json()["artifact"]["game_type"] == game_type


@pytest.mark.anyio
async def test_synchronous_generation_rejects_unsupported_game_before_pipeline(
    client, teacher_token, monkeypatch
):
    called = False

    def fake_build_module(**kwargs):
        nonlocal called
        called = True
        raise AssertionError("pipeline must not run")

    monkeypatch.setattr(orchestrator, "build_module", fake_build_module)
    res = await client.post(
        f"{API}/content/generate",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={
            "prompt": "Make a game",
            "module_type": "game",
            "level": "Intermediate",
            "game_type": "vocab.not_a_real_game",
        },
    )
    assert res.status_code == 400
    assert called is False


@pytest.mark.anyio
async def test_synchronous_generation_rejects_game_type_for_quiz(
    client, teacher_token, monkeypatch
):
    called = False

    def fake_build_module(**kwargs):
        nonlocal called
        called = True
        raise AssertionError("pipeline must not run")

    monkeypatch.setattr(orchestrator, "build_module", fake_build_module)
    res = await client.post(
        f"{API}/content/generate",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={
            "prompt": "Make a quiz",
            "module_type": "quiz",
            "level": "Intermediate",
            "game_type": "vocab.word_matching",
        },
    )
    assert res.status_code == 400
    assert called is False


def _seed_published_game(artifact: GameArtifactV2) -> tuple[int, str, int]:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt=f"phase2b {artifact.game_type}",
            module_type="game",
            level="Intermediate",
            payload=AgentPayload(
                title=artifact.title,
                text_response="body",
                questions=[],
                artifact=artifact.model_dump(),
            ),
            confidence=0.9,
            status="pending",
            artifact=artifact.model_dump(),
        )
        module = publishing_service.publish(db, created.id, owner)
        return module.id, module.share_token, module.published_version_id


def _changed_artifact(spec) -> GameArtifactV2:
    data = _artifact(spec).model_dump()
    first = data["rounds"][0]
    if spec.mechanic == "choice":
        first["evaluation"]["correct_option_ids"] = ["b"]
    elif spec.mechanic == "text_entry":
        first["evaluation"]["accepted_answers"] = ["different"]
    elif spec.mechanic == "ordering":
        first["evaluation"]["correct_order"] = list(
            reversed(first["evaluation"]["correct_order"])
        )
    else:
        first["evaluation"]["correct_matches"] = {
            "l1": "r2",
            "l2": "r1",
        }
    return GameArtifactV2.model_validate(data)


def _changed_answer(mechanic: str):
    return {
        "choice": "b",
        "text_entry": "different",
        "ordering": ["1", "2", "3"][::-1],
        "matching": {"l1": "r2", "l2": "r1"},
    }[mechanic]


def _republish(module_id: int, artifact: GameArtifactV2) -> int:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        version_service.create_version(
            db,
            module_id,
            json.dumps(artifact.model_dump()),
            description="v2",
            created_by=owner.id,
        )
        module = publishing_service.publish(db, module_id, owner)
        return module.published_version_id


@pytest.mark.anyio
@pytest.mark.parametrize("game_type", tuple(PLAYABLE_GAME_SPECS))
async def test_six_games_through_http_submission(
    client, teacher_token, game_type
):
    spec = PLAYABLE_GAME_SPECS[game_type]
    artifact = _artifact(spec)
    module_id, share, version_v1 = _seed_published_game(artifact)
    assert share and version_v1

    public = await client.get(f"{API}/content/public/activities/{share}")
    assert public.status_code == 200, public.text
    assert public.json()["published_version_id"] == version_v1
    assert "evaluation" not in json.dumps(public.json()["artifact"])

    submitted = await client.post(
        f"{API}/content/public/activities/{share}/game/rounds/0/submit",
        json={
            "answer": _correct_answer(spec.mechanic),
            "published_version_id": version_v1,
        },
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["is_correct"] is True
    assert submitted.json()["points_awarded"] == 1
    assert set(submitted.json()) == {
        "round_index",
        "is_correct",
        "points_awarded",
        "total_rounds",
    }
    for private in (
        "evaluation",
        "accepted_answers",
        "correct_option_ids",
        "correct_order",
        "correct_matches",
        "explanation",
    ):
        assert private not in submitted.text

    forged = await client.post(
        f"{API}/content/public/activities/{share}/game/rounds/0/submit",
        json={
            "answer": "definitely-wrong",
            "published_version_id": version_v1,
            "is_correct": True,
            "score": 99,
            "points_awarded": 100,
        },
    )
    assert forged.status_code == 422, forged.text

    version_v2 = _republish(module_id, _changed_artifact(spec))
    assert version_v2 != version_v1
    stale = await client.post(
        f"{API}/content/public/activities/{share}/game/rounds/0/submit",
        json={
            "answer": _correct_answer(spec.mechanic),
            "published_version_id": version_v1,
        },
    )
    assert stale.status_code == 409, stale.text
    assert stale.json() == {"detail": "Game version is no longer available"}

    current = await client.post(
        f"{API}/content/public/activities/{share}/game/rounds/0/submit",
        json={
            "answer": _changed_answer(spec.mechanic),
            "published_version_id": version_v2,
        },
    )
    assert current.status_code == 200, current.text
    assert current.json()["is_correct"] is True
    assert current.json()["points_awarded"] == 1


def test_regeneration_retains_selected_game_type(monkeypatch):
    spec = PLAYABLE_GAME_SPECS["vocab.word_matching"]
    plan = ModulePlan(title="Plan", question_count=1)
    monkeypatch.setattr(planner, "plan", lambda **_: (plan, 0, 0))

    legacy = {
        "type": "game",
        "title": "Legacy",
        "rounds": [{"prompt": "p", "answer": "a"}],
    }
    valid = _artifact(spec).model_dump()
    responses = [
        {"title": "First", "text_response": "body", "questions": [], "artifact": legacy},
        {"title": "Second", "text_response": "body", "questions": [], "artifact": valid},
    ]
    prompts: list[str] = []

    def fake_complete_json(system, user, **kwargs):
        prompts.append(user)
        return LLMResult(data=responses.pop(0))

    monkeypatch.setattr(generator_module, "complete_json", fake_complete_json)
    outcome = orchestrator.build_module(
        prompt="Make a matching game",
        level="Intermediate",
        module_type="game",
        game_type=spec.id,
    )

    assert outcome.status == "verified"
    assert len(prompts) == 2
    assert all(spec.id in prompt for prompt in prompts)
    assert outcome.payload.artifact["game_type"] == spec.id
