"""Phase 1B: server-authoritative game evaluation.

The learner never receives ``rounds[].answer`` or any accepted-alternative
field. Evaluation resolves the frozen published version, grades against the
private key, and returns only the minimal result needed by the UI.
"""

from __future__ import annotations

import json

import pytest

from app.core import cache
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.content import ContentModule
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.services import content_service, publishing_service, version_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _seed_game(
    *,
    artifact: dict,
    status: str = "published",
    owner_email: str = "teacher@test.io",
    share_token: str | None = None,
) -> tuple[int, str | None, int | None]:
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt="phase1b game",
            module_type="game",
            level="Intermediate",
            payload=AgentPayload(
                title="Phase 1B game",
                description="phase 1b",
                text_response="body",
                questions=[],
                artifact=artifact,
            ),
            confidence=0.9,
            status=status,
            artifact=artifact,
        )
        module = db.get(ContentModule, created.id)
        token = None
        if status == "published":
            module = publishing_service.publish(db, module.id, owner)
            token = module.share_token
        elif share_token:
            module.share_token = share_token
            db.commit()
            token = module.share_token
        return module.id, token, module.published_version_id


def _assert_no_answer_material(artifact: dict) -> None:
    assert artifact["rounds"]
    for round_ in artifact["rounds"]:
        for field in (
            "answer",
            "correct_answer",
            "correctAnswer",
            "correct",
            "solution",
            "accepted_answers",
            "acceptedAnswers",
            "acceptable_answers",
            "acceptableAnswers",
            "alternatives",
        ):
            assert field not in round_


def _game_artifact(
    *, rounds: list[dict], title: str = "Secret game"
) -> dict:
    return {
        "type": "game",
        "game_type": "vocab_match",
        "title": title,
        "rules": "Type the missing word.",
        "rounds": rounds,
        "scoring": "One point per correct round.",
        "completion": "Finish all rounds.",
    }


async def test_learner_artifact_still_has_no_game_answers(
    client, teacher_token, learner_token
):
    artifact = _game_artifact(
        rounds=[
            {
                "prompt": "Word starting with A",
                "answer": "alpha-answer",
                "hint": "Greek first letter",
                "accepted_answers": ["alpha-answer-alt"],
                "alternatives": ["alpha-answer-alias"],
            }
        ]
    )
    module_id, token, _ = _seed_game(artifact=artifact)
    assert token

    public = await client.get(f"{API}/content/public/activities/{token}")
    assert public.status_code == 200, public.text
    safe = public.json()["artifact"]
    _assert_no_answer_material(safe)
    assert safe["rounds"][0]["prompt"] == "Word starting with A"
    assert safe["rounds"][0]["hint"] == "Greek first letter"
    assert safe["rules"] == "Type the missing word."
    assert "alpha-answer" not in json.dumps(safe)

    h_learner = {"Authorization": f"Bearer {learner_token}"}
    detail = await client.get(f"{API}/content/{module_id}", headers=h_learner)
    assert detail.status_code == 200, detail.text
    _assert_no_answer_material(detail.json()["artifact"])

    listing = await client.get(f"{API}/content", headers=h_learner)
    assert listing.status_code == 200
    row = next(m for m in listing.json() if m["id"] == module_id)
    _assert_no_answer_material(row["artifact"])

    # The owner's authorized preview still has the private key.
    h_teacher = {"Authorization": f"Bearer {teacher_token}"}
    owner = await client.get(f"{API}/content/{module_id}", headers=h_teacher)
    assert owner.status_code == 200
    assert owner.json()["artifact"]["rounds"][0]["answer"] == "alpha-answer"


async def test_correct_answer_is_evaluated_server_side(client, teacher_token):
    artifact = _game_artifact(
        rounds=[
            {"prompt": "First", "answer": "alpha-answer"},
            {"prompt": "Second", "answer": "beta-answer"},
        ]
    )
    _, token, version = _seed_game(artifact=artifact)
    assert token and version

    res = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "  ALPHA-ANSWER  ", "published_version_id": version},
    )
    assert res.status_code == 200, res.text
    assert res.json() == {
        "round_index": 0,
        "is_correct": True,
        "points_awarded": 1,
        "total_rounds": 2,
    }
    assert "alpha-answer" not in res.text
    assert "answer" not in res.json()

    second = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/1/submit",
        json={"answer": "beta-answer", "published_version_id": version},
    )
    assert second.status_code == 200, second.text
    assert second.json()["round_index"] == 1
    assert second.json()["is_correct"] is True
    assert "beta-answer" not in second.text


async def test_incorrect_answer_does_not_reveal_key(client, teacher_token):
    artifact = _game_artifact(
        rounds=[{"prompt": "First", "answer": "alpha-answer"}]
    )
    _, token, version = _seed_game(artifact=artifact)
    assert token and version

    res = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "definitely-wrong", "published_version_id": version},
    )
    assert res.status_code == 200, res.text
    assert res.json() == {
        "round_index": 0,
        "is_correct": False,
        "points_awarded": 0,
        "total_rounds": 1,
    }
    assert "alpha-answer" not in res.text
    assert "definitely-wrong" not in res.text


async def test_accepted_alternatives_are_honoured_and_private(client, teacher_token):
    artifact = _game_artifact(
        rounds=[
            {
                "prompt": "Spell the colour",
                "answer": "colour",
                "accepted_answers": ["color", "hue"],
                "alternatives": ["tint"],
            }
        ]
    )
    _, token, version = _seed_game(artifact=artifact)
    assert token and version

    public = await client.get(f"{API}/content/public/activities/{token}")
    assert public.status_code == 200, public.text
    _assert_no_answer_material(public.json()["artifact"])

    for accepted in ("color", "hue", "tint"):
        res = await client.post(
            f"{API}/content/public/activities/{token}/game/rounds/0/submit",
            json={"answer": accepted, "published_version_id": version},
        )
        assert res.status_code == 200, res.text
        assert res.json()["is_correct"] is True
        assert res.json()["points_awarded"] == 1

    rejected = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "shade", "published_version_id": version},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["is_correct"] is False
    assert rejected.json()["points_awarded"] == 0


async def test_client_supplied_correctness_and_score_are_rejected(client, teacher_token):
    artifact = _game_artifact(
        rounds=[{"prompt": "First", "answer": "alpha-answer"}]
    )
    _, token, version = _seed_game(artifact=artifact)
    assert token and version

    forged = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={
            "answer": "definitely-wrong",
            "published_version_id": version,
            "is_correct": True,
            "points_awarded": 1,
            "score": 99,
        },
    )
    assert forged.status_code == 422, forged.text
    assert "alpha-answer" not in forged.text

    genuine = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "alpha-answer", "published_version_id": version},
    )
    assert genuine.status_code == 200, genuine.text
    assert genuine.json()["is_correct"] is True
    assert genuine.json()["points_awarded"] == 1


async def test_invalid_round_identifiers_are_rejected_safely(client, teacher_token):
    artifact = _game_artifact(
        rounds=[{"prompt": "First", "answer": "alpha-answer"}]
    )
    _, token, version = _seed_game(artifact=artifact)
    assert token and version

    for round_index in (1, 99, -1):
        res = await client.post(
            f"{API}/content/public/activities/{token}/game/rounds/{round_index}/submit",
            json={"answer": "alpha-answer", "published_version_id": version},
        )
        assert res.status_code == 404, res.text
        assert "alpha-answer" not in res.text
        assert res.json() == {"detail": "Activity or round not found"}

    malformed = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/not-a-number/submit",
        json={"answer": "alpha-answer", "published_version_id": version},
    )
    assert malformed.status_code == 422, malformed.text
    assert "alpha-answer" not in malformed.text

    missing_version = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "alpha-answer"},
    )
    assert missing_version.status_code == 422, missing_version.text


async def test_evaluation_uses_published_version_not_newer_draft(
    client, teacher_token
):
    artifact_v1 = _game_artifact(
        rounds=[{"prompt": "v1 prompt", "answer": "alpha-answer"}],
        title="Versioned game",
    )
    module_id, token, published_v1 = _seed_game(artifact=artifact_v1)
    assert token and published_v1

    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        draft_v2 = _game_artifact(
            rounds=[{"prompt": "v2 prompt", "answer": "beta-answer"}],
            title="Versioned game",
        )
        version_service.create_version(
            db,
            module_id,
            json.dumps(draft_v2),
            description="working draft v2",
            created_by=owner.id,
        )
        module = db.get(ContentModule, module_id)
        assert module.status == "published"
        assert module.published_version_id == published_v1
        assert module.current_version_id != published_v1

    # The public artifact and grading still use v1.
    public = await client.get(f"{API}/content/public/activities/{token}")
    assert public.status_code == 200, public.text
    assert public.json()["artifact"]["rounds"][0]["prompt"] == "v1 prompt"

    old_key = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "alpha-answer", "published_version_id": published_v1},
    )
    assert old_key.status_code == 200, old_key.text
    assert old_key.json()["is_correct"] is True

    new_draft_key = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "beta-answer", "published_version_id": published_v1},
    )
    assert new_draft_key.status_code == 200, new_draft_key.text
    assert new_draft_key.json()["is_correct"] is False
    assert "beta-answer" not in new_draft_key.text

    # Publishing v2 deliberately switches *new* retrievals to the new key.
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        publishing_service.publish(db, module_id, owner)
        published_v2 = db.get(ContentModule, module_id).published_version_id
    assert published_v2 and published_v2 != published_v1

    # Exact regression: a learner holding v1 cannot silently move to v2.
    stale = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "alpha-answer", "published_version_id": published_v1},
    )
    assert stale.status_code == 409, stale.text
    assert stale.json() == {"detail": "Game version is no longer available"}
    assert "alpha-answer" not in stale.text

    now_correct = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "beta-answer", "published_version_id": published_v2},
    )
    assert now_correct.status_code == 200, now_correct.text
    assert now_correct.json()["is_correct"] is True


async def test_foreign_or_invalid_version_is_rejected(client, teacher_token):
    artifact_a = _game_artifact(
        rounds=[{"prompt": "A", "answer": "alpha-answer"}], title="A"
    )
    artifact_b = _game_artifact(
        rounds=[{"prompt": "B", "answer": "beta-answer"}], title="B"
    )
    _, token_a, version_a = _seed_game(artifact=artifact_a)
    _, _, version_b = _seed_game(artifact=artifact_b)
    assert token_a and version_a and version_b and version_a != version_b

    for supplied in (version_b, 999_999):
        res = await client.post(
            f"{API}/content/public/activities/{token_a}/game/rounds/0/submit",
            json={"answer": "alpha-answer", "published_version_id": supplied},
        )
        assert res.status_code == 409, res.text
        assert res.json() == {"detail": "Game version is no longer available"}
        assert "alpha-answer" not in res.text
        assert "beta-answer" not in res.text


async def test_unpublished_and_unknown_activities_are_rejected(client, teacher_token):
    artifact = _game_artifact(
        rounds=[{"prompt": "First", "answer": "alpha-answer"}]
    )
    _, private_token, _ = _seed_game(
        artifact=artifact,
        status="draft",
        share_token="phase1b-private-token",
    )
    assert private_token

    for token in (private_token, "phase1b-unknown-token"):
        res = await client.post(
            f"{API}/content/public/activities/{token}/game/rounds/0/submit",
            json={"answer": "alpha-answer", "published_version_id": 1},
        )
        assert res.status_code == 404, res.text
        assert res.json() == {"detail": "Activity or round not found"}
        assert "alpha-answer" not in res.text


async def test_repeated_submissions_are_rate_limited(
    client, teacher_token, monkeypatch
):
    monkeypatch.setattr(settings, "game_round_attempt_limit", 2)
    monkeypatch.setattr(settings, "game_round_attempt_window_s", 300)
    cache.reset_local_store()

    artifact = _game_artifact(
        rounds=[{"prompt": "First", "answer": "alpha-answer"}]
    )
    _, token, version = _seed_game(artifact=artifact)
    assert token and version

    first = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "guess-one", "published_version_id": version},
    )
    assert first.status_code == 200
    second = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "guess-two", "published_version_id": version},
    )
    assert second.status_code == 200

    limited = await client.post(
        f"{API}/content/public/activities/{token}/game/rounds/0/submit",
        json={"answer": "alpha-answer", "published_version_id": version},
    )
    assert limited.status_code == 429, limited.text
    assert limited.json() == {"detail": "Too many attempts for this round."}
    assert "alpha-answer" not in limited.text

    # A different round has its own budget.
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        artifact_two = _game_artifact(
            rounds=[
                {"prompt": "First", "answer": "alpha-answer"},
                {"prompt": "Second", "answer": "beta-answer"},
            ]
        )
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt="phase1b game two",
            module_type="game",
            level="Intermediate",
            payload=AgentPayload(
                title="Phase 1B game two",
                description="phase 1b",
                text_response="body",
                questions=[],
                artifact=artifact_two,
            ),
            confidence=0.9,
            status="published",
            artifact=artifact_two,
        )
        module = publishing_service.publish(db, created.id, owner)
        token_two = module.share_token
        version_two = module.published_version_id

    other_round = await client.post(
        f"{API}/content/public/activities/{token_two}/game/rounds/1/submit",
        json={"answer": "beta-answer", "published_version_id": version_two},
    )
    assert other_round.status_code == 200, other_round.text
    assert other_round.json()["is_correct"] is True
