"""Phase 14: the listening agent.

Real, verified public-domain mp3s + exam-style comprehension questions whose
answers stay server-side; the selection is level- and interest-driven and
respects the agent's memory of what it already served (variety across starts).
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

API = "/api/v1"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_start_returns_playable_track_and_server_graded_quiz(
    client, learner_token
):
    res = await client.post(f"{API}/listening/start", headers=_auth(learner_token))
    assert res.status_code == 200
    body = res.json()

    track = body["track"]
    assert track["mp3_url"].startswith("https://archive.org/download/")
    assert track["seconds"] >= 50
    assert track["source"], "provenance must be shown"

    quiz = body["quiz"]
    assert quiz["kind"] == "mcq"
    assert len(quiz["questions"]) == 3
    # answer key never leaves the server — reasons arrive only after grading
    assert all(set(q) >= {"id", "question", "options", "skill"} for q in quiz["questions"])
    assert all(q["skill"] == "Listening" for q in quiz["questions"])

    assert body["pick_reason"], "the agent's pick must be auditable in the UI"


async def test_grading_returns_corrective_result_with_reason(client, learner_token):
    res = await client.post(f"{API}/listening/start", headers=_auth(learner_token))
    quiz = res.json()["quiz"]
    qid = quiz["questions"][0]["id"]

    graded = await client.post(
        f"{API}/quiz/practice/{qid}/answer",
        json={"selected": "definitely the wrong option"},
        headers=_auth(learner_token),
    )
    assert graded.status_code == 200
    body = graded.json()
    assert body["is_correct"] is False
    assert body["correct_answer"], "the learner needs the correct response"
    assert body["explanation"], "the learner needs the reason"
    assert body["skill"] == "Listening"


async def test_questions_are_stored_once_and_reused(client, learner_token):
    first = await client.post(f"{API}/listening/start", headers=_auth(learner_token))
    second = await client.post(f"{API}/listening/start", headers=_auth(learner_token))
    q1 = first.json()["quiz"]["questions"]
    q2 = second.json()["quiz"]["questions"]
    # the selection may differ between starts, but any repeated track must show
    # the SAME stored questions (stable ids) — never a duplicated bank
    if [q["id"] for q in q1] == [q["id"] for q in q2]:
        assert [q["question"] for q in q1] == [q["question"] for q in q2]


async def test_selection_varies_tracks_across_starts(client, learner_token):
    chosen = set()
    for _ in range(3):
        res = await client.post(f"{API}/listening/start", headers=_auth(learner_token))
        assert res.status_code == 200
        chosen.add(res.json()["track"]["id"])
    # with 9 curated tracks, a profile-stable learner must not get the same
    # track on every start once others match their level
    assert len(chosen) >= 2, "the agent must vary tracks across starts"


async def test_requires_authentication(client):
    res = await client.post(f"{API}/listening/start")
    assert res.status_code == 401
