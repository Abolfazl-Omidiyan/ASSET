"""Phase 1C: formal assessment lifecycle security regressions."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db.session import SessionLocal
from app.models.assessment_attempt import AssessmentAttempt
from app.models.content import ContentModule
from app.models.user import User
from app.schemas.agent import AgentPayload
from app.services import (
    assessment_service,
    content_service,
    publishing_service,
    version_service,
)

API = "/api/v1"
pytestmark = pytest.mark.anyio


async def _signup_and_login(client, email: str, role: str = "learner") -> str:
    await client.post(
        f"{API}/auth/signup",
        json={
            "name": f"{role} {email}",
            "email": email,
            "password": "password123",
            "role": role,
        },
    )
    res = await client.post(
        f"{API}/auth/login",
        json={"email": email, "password": "password123"},
    )
    return res.json()["tokens"]["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _learner_id(email: str) -> int:
    with SessionLocal() as db:
        return db.query(User).filter(User.email == email).one().id


def _seed_assessment(
    *, artifact: dict, status: str = "published"
) -> tuple[int, str | None, int | None]:
    """Create a module owned by the shared ``teacher@test.io`` fixture user."""
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        created = content_service.create_module(
            db,
            teacher_id=owner.id,
            prompt="phase1c assessment",
            module_type=str(artifact.get("type") or "quiz"),
            level="Intermediate",
            payload=AgentPayload(
                title=str(artifact.get("title") or "Phase 1C assessment"),
                description="phase 1c",
                text_response="body",
                questions=[],
                artifact=artifact,
            ),
            confidence=0.9,
            status=status,
            artifact=artifact,
        )
        module = db.get(ContentModule, created.id)
        if status == "published":
            module = publishing_service.publish(db, module.id, owner)
        return module.id, module.share_token, module.published_version_id


def _quiz(*questions: dict, title: str = "Hardening quiz") -> dict:
    return {
        "type": "quiz",
        "title": title,
        "questions": list(questions),
        "scoring": "one point each",
    }


def _question(qid: str, answer: str, **extra) -> dict:
    return {
        "id": qid,
        "question": f"Question {qid}",
        "options": ["a", "b", "c"],
        "answer": answer,
        "explanation": f"secret explanation {qid}",
        **extra,
    }


async def _published_version(client, share: str) -> int:
    res = await client.get(f"{API}/content/public/activities/{share}")
    assert res.status_code == 200, res.text
    return res.json()["published_version_id"]


async def _start(client, share: str, token: str) -> int:
    version_id = await _published_version(client, share)
    res = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=_headers(token),
        json={"published_version_id": version_id},
    )
    assert res.status_code == 200, res.text
    return res.json()["attempt_id"]


async def _submit(client, attempt_id: int, token: str, answers):
    return await client.post(
        f"{API}/content/assessment-attempts/{attempt_id}/submit",
        headers=_headers(token),
        json={"answers": answers},
    )


async def _get(client, attempt_id: int, token: str):
    return await client.get(
        f"{API}/content/assessment-attempts/{attempt_id}", headers=_headers(token)
    )


async def test_no_answer_leakage_before_submission(
    client, teacher_token, learner_token
):
    artifact = _quiz(
        _question("1", "secret-answer", skill="Vocabulary"),
        title="Secret assessment",
    )
    _, share, published_version_id = _seed_assessment(artifact=artifact)
    assert share and published_version_id

    public = await client.get(f"{API}/content/public/activities/{share}")
    assert public.status_code == 200, public.text
    public_text = public.text
    assert "secret-answer" not in public_text
    assert "secret explanation" not in public_text
    question = public.json()["artifact"]["questions"][0]
    assert "answer" not in question
    assert "explanation" not in question
    assert "scoring" not in question

    started = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=_headers(learner_token),
        json={"published_version_id": await _published_version(client, share)},
    )
    assert started.status_code == 200, started.text
    assert set(started.json()) == {"attempt_id", "status", "published_version_id"}
    assert "secret-answer" not in started.text

    attempt_id = started.json()["attempt_id"]
    fetched = await _get(client, attempt_id, learner_token)
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["result"] is None
    assert "secret-answer" not in fetched.text
    assert "secret explanation" not in fetched.text


async def test_assessment_projection_strips_answer_aliases(client, teacher_token):
    artifact = {
        "type": "exam",
        "title": "Alias exam",
        "answer_key": "top-secret",
        "sections": [
            {
                "title": "Section A",
                "instructions": "Choose one",
                "answer_key": "section-secret",
                "explanation": "section-explanation",
                "questions": [
                    {
                        "id": "1",
                        "question": "q",
                        "options": ["a", "b"],
                        "correct_option": "a",
                        "answerKey": "a",
                        "rationale": "because",
                    }
                ],
            }
        ],
    }
    _, share, _ = _seed_assessment(artifact=artifact)
    assert share

    public = await client.get(f"{API}/content/public/activities/{share}")
    assert public.status_code == 200, public.text
    data = public.json()["artifact"]
    assert "top-secret" not in json.dumps(data)
    assert "section-secret" not in json.dumps(data)
    assert "section-explanation" not in json.dumps(data)
    assert data["sections"][0]["title"] == "Section A"
    assert data["sections"][0]["instructions"] == "Choose one"
    question = data["sections"][0]["questions"][0]
    for field in ("correct_option", "answerKey", "rationale", "answer", "explanation"):
        assert field not in question
    assert question["question"] == "q"


async def test_attempt_is_owner_only(client, teacher_token, learner_token):
    artifact = _quiz(_question("1", "a"))
    _, share, _ = _seed_assessment(artifact=artifact)
    assert share

    owner_token = await _signup_and_login(client, "p1c-owner@test.io")
    other_token = await _signup_and_login(client, "p1c-other@test.io")
    attempt_id = await _start(client, share, owner_token)

    other_get = await _get(client, attempt_id, other_token)
    assert other_get.status_code == 404
    assert other_get.json() == {"detail": "Attempt not found"}

    other_submit = await _submit(
        client, attempt_id, other_token, [{"question_id": "1", "answer": "a"}]
    )
    assert other_submit.status_code == 404
    assert other_submit.json() == {"detail": "Attempt not found"}

    teacher_get = await _get(client, attempt_id, teacher_token)
    assert teacher_get.status_code == 404

    anonymous = await client.get(f"{API}/content/assessment-attempts/{attempt_id}")
    assert anonymous.status_code == 401

    owner_get = await _get(client, attempt_id, owner_token)
    assert owner_get.status_code == 200
    assert owner_get.json()["attempt_id"] == attempt_id


async def test_client_score_and_correctness_are_ignored_and_not_stored(
    client, teacher_token, learner_token
):
    artifact = _quiz(_question("1", "a"))
    _, share, _ = _seed_assessment(artifact=artifact)
    assert share
    attempt_id = await _start(client, share, learner_token)

    forged = await client.post(
        f"{API}/content/assessment-attempts/{attempt_id}/submit",
        headers=_headers(learner_token),
        json={
            "answers": [
                {
                    "question_id": "1",
                    "answer": "b",
                    "score": 99,
                    "is_correct": True,
                }
            ],
            "score": 99,
            "is_correct": True,
        },
    )
    assert forged.status_code == 200, forged.text
    body = forged.json()
    assert body["score"] == 0.0
    assert body["result"]["correct"] == 0
    assert body["result"]["results"][0]["correct"] is False

    with SessionLocal() as db:
        attempt = db.get(AssessmentAttempt, attempt_id)
        assert json.loads(attempt.answers_json) == [
            {"question_id": "1", "answer": "b"}
        ]


async def test_duplicate_submission_after_completion_is_idempotent(
    client, teacher_token, learner_token
):
    artifact = _quiz(_question("1", "a"))
    _, share, _ = _seed_assessment(artifact=artifact)
    assert share
    attempt_id = await _start(client, share, learner_token)

    first = await _submit(
        client, attempt_id, learner_token, [{"question_id": "1", "answer": "a"}]
    )
    assert first.status_code == 200, first.text
    assert first.json()["score"] == 1.0
    first_result = first.json()["result"]

    with SessionLocal() as db:
        stored_answers = db.get(AssessmentAttempt, attempt_id).answers_json

    replay = await _submit(
        client, attempt_id, learner_token, [{"question_id": "1", "answer": "b"}]
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["score"] == 1.0
    assert replay.json()["result"] == first_result

    with SessionLocal() as db:
        assert db.get(AssessmentAttempt, attempt_id).answers_json == stored_answers


async def test_invalid_submission_does_not_consume_attempt(
    client, teacher_token, learner_token
):
    artifact = _quiz(_question("1", "a"), _question("2", "b"))
    _, share, _ = _seed_assessment(artifact=artifact)
    assert share
    attempt_id = await _start(client, share, learner_token)

    duplicate = await _submit(
        client,
        attempt_id,
        learner_token,
        [
            {"question_id": "1", "answer": "a"},
            {"question_id": "1", "answer": "a"},
        ],
    )
    assert duplicate.status_code == 400
    assert "Duplicate question" in duplicate.json()["detail"]

    unknown = await _submit(
        client, attempt_id, learner_token, [{"question_id": "999", "answer": "x"}]
    )
    assert unknown.status_code == 400
    assert "Unknown question" in unknown.json()["detail"]

    still_open = await _get(client, attempt_id, learner_token)
    assert still_open.status_code == 200
    assert still_open.json()["status"] == "started"
    assert still_open.json()["score"] is None
    assert still_open.json()["result"] is None

    valid = await _submit(
        client,
        attempt_id,
        learner_token,
        [
            {"question_id": "1", "answer": "a"},
            {"question_id": "2", "answer": "wrong"},
        ],
    )
    assert valid.status_code == 200, valid.text
    assert valid.json()["score"] == 0.5


async def test_malformed_submission_payload_is_rejected(
    client, teacher_token, learner_token
):
    artifact = _quiz(_question("1", "a"))
    _, share, _ = _seed_assessment(artifact=artifact)
    assert share
    attempt_id = await _start(client, share, learner_token)

    not_a_list = await client.post(
        f"{API}/content/assessment-attempts/{attempt_id}/submit",
        headers=_headers(learner_token),
        json={"answers": "not-a-list"},
    )
    assert not_a_list.status_code == 422

    missing_question = await client.post(
        f"{API}/content/assessment-attempts/{attempt_id}/submit",
        headers=_headers(learner_token),
        json={"answers": [{"answer": "a"}]},
    )
    assert missing_question.status_code == 422

    too_long = await client.post(
        f"{API}/content/assessment-attempts/{attempt_id}/submit",
        headers=_headers(learner_token),
        json={"answers": [{"question_id": "1", "answer": "x" * 2001}]},
    )
    assert too_long.status_code == 422

    still_open = await _get(client, attempt_id, learner_token)
    assert still_open.status_code == 200
    assert still_open.json()["status"] == "started"


async def test_attempt_stays_pinned_through_draft_edit_and_republish(
    client, teacher_token, learner_token
):
    artifact_v1 = _quiz(_question("1", "a"), title="Pinned quiz")
    module_id, share, published_v1 = _seed_assessment(artifact=artifact_v1)
    assert share and published_v1
    attempt_id = await _start(client, share, learner_token)

    artifact_v2 = _quiz(_question("1", "b"), title="Pinned quiz")
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        version_service.create_version(
            db,
            module_id,
            json.dumps(artifact_v2),
            description="draft v2",
            created_by=owner.id,
        )
        module = db.get(ContentModule, module_id)
        assert module.published_version_id == published_v1
        assert module.current_version_id != published_v1

    # The attempt sees v1's key even though the working draft now says "b".
    submitted = await _submit(
        client, attempt_id, learner_token, [{"question_id": "1", "answer": "b"}]
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["score"] == 0.0

    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        publishing_service.publish(db, module_id, owner)
        module = db.get(ContentModule, module_id)
        published_v2 = module.published_version_id
        assert published_v2 != published_v1

    # Republishing does not replace the already-finished attempt's version.
    with SessionLocal() as db:
        assert db.get(AssessmentAttempt, attempt_id).published_version_id == published_v1

    old_attempt = await _get(client, attempt_id, learner_token)
    assert old_attempt.status_code == 200
    assert old_attempt.json()["score"] == 0.0

    # A new attempt sees v2.
    new_attempt_id = await _start(client, share, learner_token)
    with SessionLocal() as db:
        assert db.get(AssessmentAttempt, new_attempt_id).published_version_id == published_v2
    new_submit = await _submit(
        client, new_attempt_id, learner_token, [{"question_id": "1", "answer": "b"}]
    )
    assert new_submit.status_code == 200, new_submit.text
    assert new_submit.json()["score"] == 1.0


async def test_start_requires_the_displayed_published_version(
    client, teacher_token, learner_token
):
    artifact_v1 = _quiz(_question("1", "a"), title="Displayed version")
    module_id, share, published_v1 = _seed_assessment(artifact=artifact_v1)
    assert share and published_v1

    # A draft is never startable even though it exists on the module.
    artifact_v2 = _quiz(_question("1", "b"), title="Displayed version")
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        draft = version_service.create_version(
            db,
            module_id,
            json.dumps(artifact_v2),
            description="draft v2",
            created_by=owner.id,
        )
        draft_id = draft.id

    draft_start = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=_headers(learner_token),
        json={"published_version_id": draft_id},
    )
    assert draft_start.status_code == 409

    arbitrary = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=_headers(learner_token),
        json={"published_version_id": 999_999},
    )
    assert arbitrary.status_code == 409

    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        publishing_service.publish(db, module_id, owner)
        published_v2 = db.get(ContentModule, module_id).published_version_id
    assert published_v2 and published_v2 != published_v1

    stale = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=_headers(learner_token),
        json={"published_version_id": published_v1},
    )
    assert stale.status_code == 409
    assert stale.json() == {"detail": "Assessment version is no longer available"}

    current = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=_headers(learner_token),
        json={"published_version_id": published_v2},
    )
    assert current.status_code == 200, current.text
    with SessionLocal() as db:
        attempt = db.get(AssessmentAttempt, current.json()["attempt_id"])
        assert attempt.published_version_id == published_v2


async def test_in_progress_attempt_survives_republish(
    client, teacher_token, learner_token
):
    artifact_v1 = _quiz(_question("1", "a"), title="In progress")
    module_id, share, published_v1 = _seed_assessment(artifact=artifact_v1)
    assert share and published_v1
    attempt_id = await _start(client, share, learner_token)

    artifact_v2 = _quiz(_question("1", "b"), title="In progress")
    with SessionLocal() as db:
        owner = db.query(User).filter(User.email == "teacher@test.io").one()
        version_service.create_version(
            db,
            module_id,
            json.dumps(artifact_v2),
            description="published v2",
            created_by=owner.id,
        )
        publishing_service.publish(db, module_id, owner)

    submitted = await _submit(
        client, attempt_id, learner_token, [{"question_id": "1", "answer": "a"}]
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["score"] == 1.0


async def test_revocation_blocks_new_attempts_but_not_in_progress(
    client, teacher_token, learner_token
):
    artifact = _quiz(_question("1", "a"))
    module_id, share, published_v1 = _seed_assessment(artifact=artifact)
    assert share and published_v1
    attempt_id = await _start(client, share, learner_token)

    revoked = await client.post(
        f"{API}/content/{module_id}/unpublish", headers=_headers(teacher_token)
    )
    assert revoked.status_code == 200, revoked.text

    new_attempt = await client.post(
        f"{API}/content/public/activities/{share}/attempts",
        headers=_headers(learner_token),
        json={"published_version_id": published_v1},
    )
    assert new_attempt.status_code == 400
    assert new_attempt.json() == {"detail": "Activity not available"}

    in_progress = await _get(client, attempt_id, learner_token)
    assert in_progress.status_code == 200
    assert in_progress.json()["status"] == "started"

    submitted = await _submit(
        client, attempt_id, learner_token, [{"question_id": "1", "answer": "a"}]
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["score"] == 1.0

    after = await _get(client, attempt_id, learner_token)
    assert after.status_code == 200
    assert after.json()["status"] == "graded"


async def test_invalid_attempt_and_unsupported_activity_handling(
    client, teacher_token, learner_token
):
    missing_get = await _get(client, 999_999, learner_token)
    assert missing_get.status_code == 404
    missing_submit = await _submit(
        client, 999_999, learner_token, [{"question_id": "1", "answer": "a"}]
    )
    assert missing_submit.status_code == 404

    negative = await _get(client, -1, learner_token)
    assert negative.status_code == 404

    no_auth = await client.post(
        f"{API}/content/public/activities/whatever/attempts",
        json={"published_version_id": 1},
    )
    assert no_auth.status_code == 401

    game_artifact = {
        "type": "game",
        "title": "Not an assessment",
        "rounds": [{"prompt": "p", "answer": "a"}],
    }
    _, game_share, _ = _seed_assessment(artifact=game_artifact)
    assert game_share
    unsupported = await client.post(
        f"{API}/content/public/activities/{game_share}/attempts",
        headers=_headers(learner_token),
        json={"published_version_id": await _published_version(client, game_share)},
    )
    assert unsupported.status_code == 400
    assert unsupported.json() == {"detail": "Unsupported assessment type"}


async def test_concurrent_submissions_cannot_regrade(
    client, teacher_token, learner_token
):
    artifact = _quiz(_question("1", "a"))
    _, share, _ = _seed_assessment(artifact=artifact)
    assert share
    learner_email = "learner@test.io"
    attempt_id = await _start(client, share, learner_token)
    learner_id = _learner_id(learner_email)

    barrier = threading.Barrier(2)

    def submit(answer: str):
        with SessionLocal() as db:
            barrier.wait()
            attempt = assessment_service.submit_attempt(
                db, attempt_id, learner_id, [{"question_id": "1", "answer": answer}]
            )
            return attempt.status, attempt.score, attempt.result_json

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result() for future in (
            pool.submit(submit, "a"),
            pool.submit(submit, "b"),
        )]

    assert all(status == "graded" for status, _, _ in results)
    assert results[0] == results[1]

    with SessionLocal() as db:
        stored = db.get(AssessmentAttempt, attempt_id)
        assert stored.status == "graded"
        assert (stored.status, stored.score, stored.result_json) == results[0]


async def test_existing_grading_correctness_for_quiz_and_exam(
    client, teacher_token, learner_token
):
    quiz = _quiz(_question("1", "a"), _question("2", "b"))
    _, quiz_share, _ = _seed_assessment(artifact=quiz)
    assert quiz_share
    quiz_attempt = await _start(client, quiz_share, learner_token)
    graded = await _submit(
        client,
        quiz_attempt,
        learner_token,
        [
            {"question_id": "1", "answer": " A "},
            {"question_id": "2", "answer": "wrong"},
        ],
    )
    assert graded.status_code == 200, graded.text
    result = graded.json()["result"]
    assert result["score"] == 0.5
    assert result["correct"] == 1
    assert result["total"] == 2
    assert [row["correct"] for row in result["results"]] == [True, False]
    assert "answer" not in json.dumps(result)
    assert "explanation" not in json.dumps(result)

    exam = {
        "type": "exam",
        "title": "Sectioned exam",
        "sections": [
            {
                "title": "Section A",
                "questions": [_question("e1", "alpha")],
            },
            {
                "title": "Section B",
                "questions": [_question("e2", "beta")],
            },
        ],
    }
    _, exam_share, _ = _seed_assessment(artifact=exam)
    assert exam_share
    exam_attempt = await _start(client, exam_share, learner_token)
    exam_graded = await _submit(
        client,
        exam_attempt,
        learner_token,
        [
            {"question_id": "e1", "answer": "alpha"},
            {"question_id": "e2", "answer": "beta"},
        ],
    )
    assert exam_graded.status_code == 200, exam_graded.text
    assert exam_graded.json()["score"] == 1.0
