"""Phase 2A: catalogue, typed game contract and compatibility."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.db.session import SessionLocal
from app.games.catalogue import GAME_CATALOGUE, category_counts, get_game_type
from app.models.content import ContentModule
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.schemas.content import GameRoundSubmission
from app.schemas.game import GameArtifactV2, TextEntryEvaluation
from app.services import (
    content_service,
    game_artifact_service,
    game_service,
    publishing_service,
    version_service,
)
from app.services.artifact_projection import learner_safe_artifact

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _rounds() -> list[dict]:
    return [
        {
            "mechanic": "choice",
            "prompt": "Pick A",
            "interaction": {
                "options": [
                    {"id": "a", "text": "Option A"},
                    {"id": "b", "text": "Option B"},
                ],
                "multi_select": False,
            },
            "evaluation": {"correct_option_ids": ["a"], "points": 2},
        },
        {
            "mechanic": "text_entry",
            "prompt": "Type hello",
            "interaction": {"placeholder": "word", "max_length": 50},
            "evaluation": {"accepted_answers": ["hello", "hi"], "points": 1},
        },
        {
            "mechanic": "ordering",
            "prompt": "Order the items",
            "interaction": {
                "items": [
                    {"id": "1", "text": "One"},
                    {"id": "2", "text": "Two"},
                ]
            },
            "evaluation": {"correct_order": ["1", "2"], "points": 3},
        },
        {
            "mechanic": "matching",
            "prompt": "Match left to right",
            "interaction": {
                "left_items": [{"id": "l1", "text": "Left one"}],
                "right_items": [{"id": "r1", "text": "Right one"}],
            },
            "evaluation": {"correct_matches": {"l1": "r1"}, "points": 4},
        },
    ]


def _v2_artifact(*, rounds: list[dict] | None = None, game_type: str = "integrated.speed_challenge") -> dict:
    return {
        "type": "game",
        "schema_version": 2,
        "game_type": game_type,
        "category": "integrated",
        "skill": "Integrated",
        "title": "Foundation game",
        "instructions": "Complete each round.",
        "level": "B1",
        "media": {},
        "accessibility": {
            "instructions": "Use Tab and Enter.",
            "keyboard_hint": "Every control is a button or input.",
        },
        "rounds": rounds or _rounds(),
    }


def _seed_v2_game(artifact: dict) -> tuple[int, str, int]:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt="phase2a game",
            module_type="game",
            level="Intermediate",
            payload=AgentPayload(
                title="Foundation game",
                description="phase 2a",
                text_response="body",
                questions=[],
                artifact=artifact,
            ),
            confidence=0.9,
            status="pending",
            artifact=artifact,
        )
        module = publishing_service.publish(db, created.id, owner)
        assert module.share_token and module.published_version_id
        return module.id, module.share_token, module.published_version_id


def test_catalogue_has_80_unique_namespaced_games():
    ids = [entry.id for entry in GAME_CATALOGUE]
    names = [entry.name for entry in GAME_CATALOGUE]
    assert len(ids) == 80
    assert len(set(ids)) == 80
    assert len(set(names)) == 80
    assert all("." in game_id for game_id in ids)
    assert all(entry.category in category_counts() for entry in GAME_CATALOGUE)
    assert sum(
        entry.implementation_status == "implemented" for entry in GAME_CATALOGUE
    ) == 11
    assert sum(
        entry.implementation_status == "planned" for entry in GAME_CATALOGUE
    ) == 69
    assert category_counts() == {
        "vocabulary": 15,
        "grammar": 15,
        "listening": 10,
        "reading": 10,
        "speaking": 10,
        "integrated": 20,
    }
    assert get_game_type("vocab.word_matching") is not None


def test_legacy_artifact_remains_legacy():
    legacy = {
        "type": "game",
        "title": "Legacy",
        "rounds": [{"prompt": "p", "answer": "a"}],
    }
    parsed = game_artifact_service.parse_game_artifact(legacy)
    assert parsed.schema_version == 1
    assert parsed.legacy is legacy
    assert parsed.typed is None


def test_unknown_game_schema_version_is_rejected():
    artifact = _v2_artifact()
    artifact["schema_version"] = 3
    with pytest.raises(ValueError, match="Unsupported game schema version"):
        game_artifact_service.parse_game_artifact(artifact)


def test_typed_artifact_validates_and_initial_mechanics_evaluate():
    artifact = GameArtifactV2.model_validate(_v2_artifact())
    assert artifact.schema_version == 2
    assert [round_.mechanic for round_ in artifact.rounds] == [
        "choice",
        "text_entry",
        "ordering",
        "matching",
    ]

    cases = [
        (0, "a", 2, False),
        (1, "hi", 1, True),
        (2, ["1", "2"], 3, False),
        (3, {"l1": "r1"}, 4, False),
    ]
    for index, answer, points, alternative in cases:
        loaded = game_service.LoadedGameRound(
            round_index=index,
            total_rounds=len(artifact.rounds),
            typed_round=artifact.rounds[index],
            game_type=artifact.game_type,
        )
        result = game_service.evaluate_answer(loaded, answer)
        assert result.is_correct is True
        assert result.points_awarded == points
        assert result.accepted_alternative is alternative

    wrong = game_service.LoadedGameRound(
        round_index=2,
        total_rounds=len(artifact.rounds),
        typed_round=artifact.rounds[2],
    )
    assert game_service.evaluate_answer(wrong, ["2", "1"]).is_correct is False


def test_invalid_game_type_and_malformed_interactions_are_rejected():
    unknown = _v2_artifact(game_type="vocab.not_a_real_game")
    with pytest.raises(ValueError, match="Unknown game type"):
        game_artifact_service.validate_game_artifact(unknown)

    bad_choice = _v2_artifact(
        rounds=[
            {
                "mechanic": "choice",
                "prompt": "Pick",
                "interaction": {
                    "options": [{"id": "a", "text": "A"}],
                    "multi_select": False,
                },
                "evaluation": {"correct_option_ids": ["missing"], "points": 1},
            }
        ]
    )
    with pytest.raises((ValidationError, ValueError)):
        game_artifact_service.validate_game_artifact(bad_choice)

    bad_order = _v2_artifact(
        rounds=[
            {
                "mechanic": "ordering",
                "prompt": "Order",
                "interaction": {
                    "items": [
                        {"id": "1", "text": "One"},
                        {"id": "2", "text": "Two"},
                    ]
                },
                "evaluation": {"correct_order": ["1"], "points": 1},
            }
        ]
    )
    with pytest.raises((ValidationError, ValueError)):
        game_artifact_service.validate_game_artifact(bad_order)

    bad_match = _v2_artifact(
        rounds=[
            {
                "mechanic": "matching",
                "prompt": "Match",
                "interaction": {
                    "left_items": [{"id": "l1", "text": "L"}],
                    "right_items": [{"id": "r1", "text": "R"}],
                },
                "evaluation": {"correct_matches": {}, "points": 1},
            }
        ]
    )
    with pytest.raises((ValidationError, ValueError)):
        game_artifact_service.validate_game_artifact(bad_match)


def test_oversized_game_answers_are_rejected():
    base = {"published_version_id": 1}
    with pytest.raises(ValidationError):
        GameRoundSubmission.model_validate(
            {**base, "answer": ["a"] * 101}
        )
    with pytest.raises(ValidationError):
        GameRoundSubmission.model_validate({**base, "answer": "x" * 1001})
    with pytest.raises(ValidationError):
        GameRoundSubmission.model_validate(
            {**base, "answer": {str(i): "a" for i in range(101)}}
        )
    with pytest.raises(ValidationError):
        GameRoundSubmission.model_validate(
            {**base, "answer": {"x" * 101: "a"}}
        )


def test_oversized_accepted_answers_are_rejected():
    with pytest.raises(ValidationError):
        TextEntryEvaluation(accepted_answers=["a"] * 51)
    with pytest.raises(ValidationError):
        TextEntryEvaluation(accepted_answers=["x" * 501])


def test_private_evaluation_is_projected_out_without_mutation():
    raw = _v2_artifact()
    safe = learner_safe_artifact(raw, "game")
    rendered = json.dumps(safe)
    for private in (
        "evaluation",
        "correct_option_ids",
        "accepted_answers",
        "correct_order",
        "correct_matches",
        "points",
    ):
        assert private not in rendered
    assert safe["rounds"][0]["interaction"]["options"][0]["text"] == "Option A"
    assert safe["rounds"][1]["interaction"]["placeholder"] == "word"
    assert safe["rounds"][2]["interaction"]["items"][0]["text"] == "One"
    assert raw["rounds"][0]["evaluation"]["correct_option_ids"] == ["a"]


async def test_typed_game_retrieval_and_submission_use_publication(
    client, teacher_token
):
    artifact = _v2_artifact()
    _, share, version_id = _seed_v2_game(artifact)

    public = await client.get(f"{API}/content/public/activities/{share}")
    assert public.status_code == 200, public.text
    body = public.json()
    assert body["published_version_id"] == version_id
    assert body["artifact"]["schema_version"] == 2
    assert "evaluation" not in json.dumps(body["artifact"])

    forged = await client.post(
        f"{API}/content/public/activities/{share}/game/rounds/0/submit",
        json={
            "answer": "b",
            "published_version_id": version_id,
            "is_correct": True,
            "score": 99,
        },
    )
    assert forged.status_code == 422, forged.text

    answers = ["a", "hello", ["1", "2"], {"l1": "r1"}]
    expected_points = [2, 1, 3, 4]
    for index, (answer, points) in enumerate(zip(answers, expected_points)):
        res = await client.post(
            f"{API}/content/public/activities/{share}/game/rounds/{index}/submit",
            json={"answer": answer, "published_version_id": version_id},
        )
        assert res.status_code == 200, res.text
        assert res.json()["is_correct"] is True
        assert res.json()["points_awarded"] == points
        assert res.json()["total_rounds"] == 4


async def test_typed_game_stale_version_returns_409(client, teacher_token):
    artifact_v1 = _v2_artifact()
    module_id, share, version_v1 = _seed_v2_game(artifact_v1)

    artifact_v2 = _v2_artifact(
        rounds=[
            {
                "mechanic": "choice",
                "prompt": "Pick B",
                "interaction": {
                    "options": [
                        {"id": "a", "text": "Option A"},
                        {"id": "b", "text": "Option B"},
                    ],
                    "multi_select": False,
                },
                "evaluation": {"correct_option_ids": ["b"], "points": 2},
            }
        ]
    )
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        version_service.create_version(
            db,
            module_id,
            json.dumps(artifact_v2),
            description="v2",
            created_by=owner.id,
        )
        publishing_service.publish(db, module_id, owner)
        version_v2 = db.get(ContentModule, module_id).published_version_id
    assert version_v2 != version_v1

    stale = await client.post(
        f"{API}/content/public/activities/{share}/game/rounds/0/submit",
        json={"answer": "a", "published_version_id": version_v1},
    )
    assert stale.status_code == 409, stale.text
    assert stale.json() == {"detail": "Game version is no longer available"}

    current = await client.post(
        f"{API}/content/public/activities/{share}/game/rounds/0/submit",
        json={"answer": "b", "published_version_id": version_v2},
    )
    assert current.status_code == 200, current.text
    assert current.json()["is_correct"] is True
