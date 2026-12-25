"""Batch 1 catalogue activation: strict-eligibility invariants, catalogue
API, and representative generation→projection→grading pipeline checks.

Eligibility (strict): planned games whose base mechanic is already
implemented (choice/text_entry/ordering/matching), with no required media
assets, no wrappers, and a deterministic evaluation strategy.
"""

from __future__ import annotations

import pytest

from app.games.catalogue import GAME_CATALOGUE, validate_catalogue
from app.services.artifact_projection import learner_safe_artifact
from app.services.game_artifact_service import parse_game_artifact
from app.services.game_service import LoadedGameRound, evaluate_answer

pytestmark = pytest.mark.anyio

BATCH1_IDS = {
    "vocab.word_scramble",
    "vocab.word_association",
    "vocab.word_formation",
    "vocab.guess_the_word",
    "grammar.tense_challenge",
    "grammar.sentence_transformation",
    "grammar.error_correction",
    "grammar.question_builder",
    "grammar.verb_conjugation",
    "grammar.conditional_challenge",
    "grammar.passive_voice_challenge",
    "grammar.grammar_quiz",
    "integrated.mystery_word",
    "integrated.emoji_vocabulary_quiz",
    "integrated.dialogue_ordering",
}

_EXISTING_MECHANICS = {"choice", "text_entry", "ordering", "matching"}
_DETERMINISTIC_EVALS = {"exact_choice", "normalized_text", "accepted_set", "exact_order", "exact_matching"}


BATCH1B_IDS = {
    "reading.main_idea_challenge",
    "reading.scanning_challenge",
    "reading.headline_matching",
    "reading.missing_sentence",
}


def test_catalogue_invariants_and_batch1_activation():
    validate_catalogue()
    implemented = {e.id for e in GAME_CATALOGUE if e.implementation_status == "implemented"}
    assert BATCH1_IDS <= implemented
    assert BATCH1B_IDS <= implemented
    assert len(implemented) == 30
    for e in GAME_CATALOGUE:
        if e.implementation_status != "implemented":
            continue
        assert e.base_mechanic in _EXISTING_MECHANICS, e.id
        assert e.renderer_id in _EXISTING_MECHANICS, e.id
        assert e.evaluation_strategy_id in _DETERMINISTIC_EVALS, e.id
        # Inline passage text is content, not an external media dependency.
        assert set(e.media_assets_required) <= {"passage"}, e.id
        assert not e.wrappers, e.id
        assert all(m in _EXISTING_MECHANICS for m in e.composition), e.id


async def test_catalogue_endpoint_requires_auth_and_lists_games(client, teacher_token):
    res = await client.get("/api/v1/studio/games/catalogue")
    assert res.status_code == 401

    res = await client.get(
        "/api/v1/studio/games/catalogue",
        headers={"Authorization": f"Bearer {teacher_token}"},
    )
    assert res.status_code == 200, res.text
    games = res.json()["games"]
    assert len(games) == 80
    by_id = {g["id"]: g for g in games}
    for gid in BATCH1_IDS:
        assert by_id[gid]["implementation_status"] == "implemented"
    assert by_id["vocab.word_matching"]["implementation_status"] == "implemented"
    assert by_id["speaking.pronunciation_challenge"]["implementation_status"] == "planned"


def _representative_artifacts():
    scramble = {
        "type": "game", "schema_version": 2,
        "game_type": "vocab.word_scramble", "category": "vocabulary",
        "skill": "Vocabulary", "title": "Word Scramble",
        "instructions": "Unscramble the word.",
        "rounds": [{
            "mechanic": "text_entry",
            "prompt": "Unscramble: evatrrl",
            "interaction": {"placeholder": "your answer", "max_length": 50},
            "evaluation": {"accepted_answers": ["travel"], "points": 2},
        }],
    }
    builder = {
        "type": "game", "schema_version": 2,
        "game_type": "grammar.question_builder", "category": "grammar",
        "skill": "Grammar", "title": "Question Builder",
        "instructions": "Order the words to make a question.",
        "rounds": [{
            "mechanic": "ordering",
            "prompt": "Where / you / live / do / ?",
            "interaction": {"items": [
                {"id": "w1", "text": "Where"},
                {"id": "w2", "text": "do"},
                {"id": "w3", "text": "you"},
                {"id": "w4", "text": "live"},
            ]},
            "evaluation": {"correct_order": ["w1", "w2", "w3", "w4"], "points": 3},
        }],
    }
    return scramble, builder


def test_batch1b_reading_games_parse_project_and_grade():
    # Inline-passage policy: passage lives in prompt text (no external asset);
    # learner projection must not carry evaluation keys; grading via existing
    # evaluators scores exact matches.
    import json as _json

    passage = (
        "Lisbon is a bright city by the sea. Many visitors come for the "
        "old streets, the food, and the music called fado."
    )
    headline = {
        "type": "game", "schema_version": 2,
        "game_type": "reading.headline_matching", "category": "reading",
        "skill": "Reading", "title": "Headline Matching",
        "instructions": "Match each headline with its text.",
        "rounds": [{
            "mechanic": "matching",
            "prompt": passage,
            "interaction": {
                "left_items": [{"id": "h1", "text": "A City by the Sea"}],
                "right_items": [{"id": "t1", "text": passage}],
            },
            "evaluation": {"correct_matches": {"h1": "t1"}, "points": 3},
        }],
    }
    scanning = {
        "type": "game", "schema_version": 2,
        "game_type": "reading.scanning_challenge", "category": "reading",
        "skill": "Reading", "title": "Scanning Challenge",
        "instructions": passage,
        "rounds": [{
            "mechanic": "text_entry",
            "prompt": "Which city is described in the passage?",
            "interaction": {"placeholder": "your answer", "max_length": 50},
            "evaluation": {"accepted_answers": ["Lisbon"], "points": 2},
        }],
    }
    for artifact, correct, wrong, points in (
        (headline, {"h1": "t1"}, {"h1": "nope"}, 3),
        (scanning, "Lisbon", "Porto", 2),
    ):
        parsed = parse_game_artifact(artifact)
        assert parsed.typed is not None
        safe = learner_safe_artifact(artifact, "game")
        assert "evaluation" not in _json.dumps(safe)
        assert "correct_matches" not in _json.dumps(safe)
        loaded = LoadedGameRound(
            round_index=0, total_rounds=1,
            typed_round=parsed.typed.rounds[0], game_type=parsed.typed.game_type,
        )
        assert evaluate_answer(loaded, correct).points_awarded == points
        assert evaluate_answer(loaded, wrong).is_correct is False


def test_representative_games_parse_project_and_grade():
    scramble, builder = _representative_artifacts()
    for artifact, correct_answer, wrong_answer, points in (
        (scramble, "travel", "travelx", 2),
        (builder, ["w1", "w2", "w3", "w4"], ["w4", "w3", "w2", "w1"], 3),
    ):
        parsed = parse_game_artifact(artifact)
        assert parsed.typed is not None
        # Learner-safe projection carries no answer key material.
        safe = learner_safe_artifact(artifact, "game")
        import json as _json

        assert "evaluation" not in _json.dumps(safe)
        loaded = LoadedGameRound(
            round_index=0, total_rounds=1,
            typed_round=parsed.typed.rounds[0], game_type=parsed.typed.game_type,
        )
        assert evaluate_answer(loaded, correct_answer).points_awarded == points
        wrong = evaluate_answer(loaded, wrong_answer)
        assert wrong.is_correct is False and wrong.points_awarded == 0
