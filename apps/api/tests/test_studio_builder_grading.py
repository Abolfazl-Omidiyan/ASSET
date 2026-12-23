"""Phase T2-B2: server-side grading for published Studio apps.

Manifests are immutable and server-only; learners submit answers (never
scores); grading reuses GameV2 evaluators; the attempt row and all
progress/mastery updates commit atomically; unverified T2-B1 records never
touch trusted mastery.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models.progress import Attempt, SkillMastery
from app.models.studio_app import StudioAppAttempt, StudioAppVersion
from app.models.user import User
from app.services.builder import service as builder_service
from tests.test_studio_builder_attempts import _learner, _payload
from tests.test_studio_builder_github import _make_project
from tests.test_studio_builder_publishing import _build

pytestmark = pytest.mark.anyio


def _manifest(**over):
    base = {
        "type": "game",
        "schema_version": 2,
        "game_type": "vocab.word_matching",
        "category": "vocabulary",
        "skill": "Vocabulary",
        "title": "Travel Words",
        "rounds": [
            {
                "mechanic": "choice",
                "prompt": "What does itinerary mean?",
                "interaction": {"options": [
                    {"id": "KEY-CORRECT-1", "text": "a plan of a journey"},
                    {"id": "opt-b", "text": "a cup of tea"},
                ]},
                "evaluation": {"correct_option_ids": ["KEY-CORRECT-1"], "points": 2},
            },
            {
                "mechanic": "text_entry",
                "prompt": "Type the document you need to cross a border.",
                "evaluation": {"accepted_answers": ["passport"], "points": 1},
            },
            {
                "mechanic": "matching",
                "prompt": "Match the words with their meanings.",
                "interaction": {
                    "left_items": [
                        {"id": "w1", "text": "luggage"},
                        {"id": "w2", "text": "departure"},
                    ],
                    "right_items": [
                        {"id": "d1", "text": "bags you take on a trip"},
                        {"id": "d2", "text": "when a vehicle leaves"},
                    ],
                },
                "evaluation": {"correct_matches": {"w1": "d1", "w2": "d2"}, "points": 3},
            },
            {
                "mechanic": "ordering",
                "prompt": "Put the travel steps in order.",
                "interaction": {"items": [
                    {"id": "n1", "text": "pack your bags"},
                    {"id": "n2", "text": "travel to the airport"},
                    {"id": "n3", "text": "arrive at your destination"},
                ]},
                "evaluation": {"correct_order": ["n1", "n2", "n3"], "points": 2},
            },
        ],
    }
    base.update(over)
    return base


CORRECT_ANSWERS = [
    {"round_index": 0, "answer": "KEY-CORRECT-1"},
    {"round_index": 1, "answer": "Passport"},
    {"round_index": 2, "answer": {"w1": "d1", "w2": "d2"}},
    {"round_index": 3, "answer": ["n1", "n2", "n3"]},
]


def _setup_graded(db, manifest=None):
    owner, project = _make_project(db)
    vid = _build(db, owner=owner, project=project)
    # Stub builds now auto-register the reference-game manifest (T2-B3);
    # clear it so these tests exercise explicit registration of their own.
    version = db.get(StudioAppVersion, vid)
    version.grading_manifest_json = None
    version.grading_manifest_hash = None
    db.commit()
    builder_service.register_grading_manifest(db, project, vid, manifest or _manifest())
    summary = builder_service.publish_app_version(db, project, vid)
    learner = _learner(db)
    cap = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]
    return owner, project, vid, summary["share_token"], learner, cap


def _graded_payload(answers=None, key="graded-attempt-0001"):
    return {"idempotency_key": key, "answers": answers if answers is not None else CORRECT_ANSWERS}


def test_manifest_registration_hash_immutable_and_idempotent():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build(db, owner=owner, project=project)
        version = db.get(StudioAppVersion, vid)
        version.grading_manifest_json = None
        version.grading_manifest_hash = None
        db.commit()
        first = builder_service.register_grading_manifest(db, project, vid, _manifest())
        assert first["already_registered"] is False
        assert len(first["manifest_hash"]) == 64

        again = builder_service.register_grading_manifest(db, project, vid, _manifest())
        assert again["already_registered"] is True
        assert again["manifest_hash"] == first["manifest_hash"]

        changed = _manifest()
        changed["rounds"][0]["evaluation"]["points"] = 5
        with pytest.raises(HTTPException) as ei:
            builder_service.register_grading_manifest(db, project, vid, changed)
        assert ei.value.status_code == 409


def test_manifest_registration_rejects_invalid_speaking_and_failed_version():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build(db, owner=owner, project=project)

        invalid = _manifest()
        invalid["rounds"][0]["evaluation"]["correct_option_ids"] = ["nope"]
        with pytest.raises(HTTPException) as ei:
            builder_service.register_grading_manifest(db, project, vid, invalid)
        assert ei.value.status_code == 422

        speaking = _manifest(
            game_type="speaking.pronunciation_challenge", category="speaking",
            rounds=[{
                "mechanic": "text_entry", "prompt": "Say the word.",
                "evaluation": {"accepted_answers": ["passport"], "points": 1},
            }],
        )
        with pytest.raises(HTTPException) as ei:
            builder_service.register_grading_manifest(db, project, vid, speaking)
        assert ei.value.status_code == 422

        failed = StudioAppVersion(
            project_id=project.id, version_number=99, manifest_json="{}",
            template_version="vite-react-ts-1", artifact_key=None,
            build_status="failed", created_by=owner.id,
        )
        db.add(failed)
        db.commit()
        with pytest.raises(HTTPException) as ei:
            builder_service.register_grading_manifest(db, project, failed.id, _manifest())
        assert ei.value.status_code == 409

        with pytest.raises(HTTPException) as ei:
            builder_service.register_grading_manifest(db, project, 999999, _manifest())
        assert ei.value.status_code == 404


def test_graded_correct_answers_score_and_mastery():
    with SessionLocal() as db:
        _owner, _project, _vid, share, learner, cap = _setup_graded(db)
        result = builder_service.submit_graded_app_attempt(
            db, share, learner, cap, _graded_payload()
        )
        assert result["verification"] == "server_graded"
        assert result["server_score"] == 8
        assert result["server_max_score"] == 8
        assert result["completed"] is True
        assert [r["correct"] for r in result["rounds"]] == [True, True, True, True]

        mastery = db.scalar(
            select(SkillMastery).where(
                SkillMastery.learner_id == learner.id, SkillMastery.skill == "Vocabulary"
            )
        )
        assert mastery is not None
        assert mastery.attempts == 4 and mastery.correct == 4
        graded_attempts = db.scalars(
            select(Attempt).where(Attempt.learner_id == learner.id)
        ).all()
        assert len(graded_attempts) == 4


def test_graded_incorrect_answers_per_mechanic():
    with SessionLocal() as db:
        _owner, _project, _vid, share, learner, cap = _setup_graded(db)
        wrong = [
            {"round_index": 0, "answer": "opt-b"},
            {"round_index": 1, "answer": "ticket"},
            {"round_index": 2, "answer": {"w1": "d2", "w2": "d1"}},
            {"round_index": 3, "answer": ["n3", "n2", "n1"]},
        ]
        result = builder_service.submit_graded_app_attempt(
            db, share, learner, cap, _graded_payload(wrong)
        )
        assert result["server_score"] == 0
        assert [r["correct"] for r in result["rounds"]] == [False, False, False, False]
        mastery = db.scalar(
            select(SkillMastery).where(SkillMastery.learner_id == learner.id)
        )
        assert mastery.attempts == 4 and mastery.correct == 0


def test_integrated_manifest_grades_supported_rounds():
    manifest = _manifest(
        game_type="integrated.vocabulary_treasure_hunt",
        category="integrated",
        rounds=[
            _manifest()["rounds"][0],
            _manifest()["rounds"][1],
        ],
    )
    with SessionLocal() as db:
        _owner, _project, _vid, share, learner, cap = _setup_graded(db, manifest)
        result = builder_service.submit_graded_app_attempt(
            db, share, learner, cap,
            _graded_payload([
                {"round_index": 0, "answer": "KEY-CORRECT-1"},
                {"round_index": 1, "answer": "passport"},
            ]),
        )
        assert result["server_score"] == 3 and result["server_max_score"] == 3


def test_graded_rejects_bad_round_sets_and_capability_problems():
    with SessionLocal() as db:
        _owner, project, _vid, share, learner, cap = _setup_graded(db)
        other = _learner(db)

        cases = [
            _graded_payload(CORRECT_ANSWERS[:3]),                          # missing round
            _graded_payload(CORRECT_ANSWERS + [CORRECT_ANSWERS[0]]),       # duplicate
            _graded_payload(CORRECT_ANSWERS + [{"round_index": 99, "answer": "x"}]),
            _graded_payload([{"round_index": 0, "answer": "x" * 20000}] + CORRECT_ANSWERS[1:]),
        ]
        for bad in cases:
            with pytest.raises(HTTPException) as ei:
                builder_service.submit_graded_app_attempt(db, share, learner, cap, bad)
            assert ei.value.status_code == 422

        expired = builder_service.mint_attempt_token(db, project.id, learner, ttl=-10)["attempt_token"]
        with pytest.raises(HTTPException) as ei:
            builder_service.submit_graded_app_attempt(db, share, learner, expired, _graded_payload())
        assert ei.value.status_code == 403

        with pytest.raises(HTTPException) as ei:
            builder_service.submit_graded_app_attempt(db, share, other, cap, _graded_payload())
        assert ei.value.status_code == 403


def test_graded_version_mismatch_and_unpublished_rejected():
    with SessionLocal() as db:
        owner, project, _v1, share, learner, cap_v1 = _setup_graded(db)
        v2 = _build(db, owner=owner, project=project, text='Change the title to "Airport Adventure"')
        # v2 carry its auto-registered reference manifest (T2-B3); publishing
        # it must invalidate the v1 capability (409 at submit).
        builder_service.publish_app_version(db, project, v2)
        with pytest.raises(HTTPException) as ei:
            builder_service.submit_graded_app_attempt(db, share, learner, cap_v1, _graded_payload())
        assert ei.value.status_code == 409

        builder_service.unpublish_app(db, project)
        with pytest.raises(HTTPException) as ei:
            builder_service.mint_attempt_token(db, project.id, learner)
        assert ei.value.status_code == 404


def test_graded_without_manifest_is_conflict_not_fabricated_grade():
    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build(db, owner=owner, project=project)
        # Simulate a non-game app: no auto-registered manifest (T2-B3 stub
        # builds register one automatically; clear to exercise the 409 path).
        version = db.get(StudioAppVersion, vid)
        version.grading_manifest_json = None
        version.grading_manifest_hash = None
        db.commit()
        summary = builder_service.publish_app_version(db, project, vid)
        learner = _learner(db)
        cap = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]
        with pytest.raises(HTTPException) as ei:
            builder_service.submit_graded_app_attempt(
                db, summary["share_token"], learner, cap, _graded_payload()
            )
        assert ei.value.status_code == 409


def test_graded_idempotent_retry_single_attempt_and_mastery():
    with SessionLocal() as db:
        _owner, _project, _vid, share, learner, cap = _setup_graded(db)
        first = builder_service.submit_graded_app_attempt(db, share, learner, cap, _graded_payload())
        second = builder_service.submit_graded_app_attempt(db, share, learner, cap, _graded_payload())
        assert second["attempt_id"] == first["attempt_id"]
        assert second["deduplicated"] is True
        assert db.scalar(select(func.count(StudioAppAttempt.id)).where(
            StudioAppAttempt.learner_id == learner.id)) == 1
        mastery = db.scalar(select(SkillMastery).where(SkillMastery.learner_id == learner.id))
        assert mastery.attempts == 4  # not doubled by the retry


def test_graded_progress_failure_rolls_back_everything(monkeypatch):
    from app.services import progress_service

    calls = {"n": 0}
    original = progress_service.record_attempt

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("injected progress failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(progress_service, "record_attempt", flaky)
    with SessionLocal() as db:
        _owner, _project, _vid, share, learner, cap = _setup_graded(db)
        with pytest.raises(RuntimeError):
            builder_service.submit_graded_app_attempt(db, share, learner, cap, _graded_payload())
        db.expire_all()
        assert db.scalar(select(func.count(StudioAppAttempt.id)).where(
            StudioAppAttempt.learner_id == learner.id)) == 0
        assert db.scalar(select(func.count(Attempt.id)).where(
            Attempt.learner_id == learner.id)) == 0
        assert db.scalar(select(func.count(SkillMastery.id)).where(
            SkillMastery.learner_id == learner.id)) == 0


def test_unverified_attempt_never_updates_mastery():
    with SessionLocal() as db:
        _owner, project, _vid, share, learner, _cap = _setup_graded(db)
        cap = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]
        result = builder_service.submit_app_attempt(db, share, learner, cap, _payload())
        assert result["verification"] == "client_reported_unverified"
        assert db.scalar(select(func.count(Attempt.id)).where(
            Attempt.learner_id == learner.id)) == 0
        assert db.scalar(select(func.count(SkillMastery.id)).where(
            SkillMastery.learner_id == learner.id)) == 0


def test_answer_keys_absent_from_public_and_graded_responses():
    with SessionLocal() as db:
        _owner, _project, _vid, share, learner, cap = _setup_graded(db)
        result = builder_service.submit_graded_app_attempt(
            db, share, learner, cap,
            _graded_payload([
                {"round_index": 0, "answer": "opt-b"},
                {"round_index": 1, "answer": "ticket"},
                {"round_index": 2, "answer": {"w1": "d2", "w2": "d1"}},
                {"round_index": 3, "answer": ["n3", "n2", "n1"]},
            ]),
        )
        rendered = str(result)
        assert "KEY-CORRECT-1" not in rendered
        assert "correct_option_ids" not in rendered
        assert "evaluation" not in rendered
        data, _ = builder_service.read_published_preview_file(db, share, "")
        assert b"KEY-CORRECT-1" not in data
        assert b"correct_option_ids" not in data


def test_reference_game_full_loop_stub_build_publish_grade():
    # T2-B3: stub template build injects learner-safe bundle data (random
    # uncorrelated ids, no pairings) and registers the private manifest;
    # publishing + graded submission then score 70/70 with mastery writes.
    import json as _json
    import re as _re

    from app.models.progress import SkillMastery
    from app.models.user import User as _User

    with SessionLocal() as db:
        owner, project = _make_project(db)
        vid = _build(db, owner=owner, project=project,
                     text="Create a B1 travel vocabulary matching game.")
        version = db.get(StudioAppVersion, vid)
        assert version.grading_manifest_hash

        stored = builder_service.get_app_file(db, project, vid, "src/App.tsx")["content"]
        assert "correct_matches" not in stored
        assert "evaluation" not in stored
        words = _json.loads(_re.search(r"const WORDS_BUNDLE.*?=\s*(\[.*?\]);", stored, _re.DOTALL).group(1))
        defs = _json.loads(_re.search(r"const DEFS_BUNDLE.*?=\s*(\[.*?\]);", stored, _re.DOTALL).group(1))
        word_ids = {w["id"] for w in words}
        def_ids = {d["id"] for d in defs}
        assert not (word_ids & def_ids)  # uncorrelated id spaces

        summary = builder_service.publish_app_version(db, project, vid)
        learner = _learner(db)
        cap = builder_service.mint_attempt_token(db, project.id, learner)["attempt_token"]
        def_by_text = {d["text"]: d["id"] for d in defs}
        answers = [
            {"round_index": i, "answer": {w["id"]: def_by_text[definition]}}
            for i, (w, (_word, definition)) in enumerate(
                zip(words, builder_service._REFERENCE_GAME_PAIRS)
            )
        ]
        result = builder_service.submit_graded_app_attempt(
            db, summary["share_token"], learner, cap,
            {"idempotency_key": "b3-loop-attempt-01", "answers": answers},
        )
        assert result["verification"] == "server_graded"
        assert result["server_score"] == 70 and result["server_max_score"] == 70
        mastery = db.scalar(
            select(SkillMastery).where(
                SkillMastery.learner_id == learner.id,
                SkillMastery.skill == "B1 Travel Vocabulary",
            )
        )
        assert mastery is not None and mastery.attempts == 7 and mastery.correct == 7
        assert db.get(_User, learner.id) is not None


async def test_router_register_and_graded_flow(client):
    import secrets as _secrets

    email = f"t2b2-{_secrets.token_hex(4)}@example.com"
    pw = _secrets.token_urlsafe(16) + "A1!"
    r = await client.post("/api/v1/auth/signup", json={
        "name": "T2B2 Owner", "email": email, "password": pw, "role": "teacher"})
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    token = r.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == email))
        from app.models.studio_project import StudioProject

        project = StudioProject(
            owner_id=owner.id, chat_session_id=f"t2b2-{_secrets.token_hex(4)}",
            title="T2B2 router", status="draft", kind="app",
        )
        db.add(project)
        db.commit()
        db.refresh(project)
        pid = project.id
        vid = _build(db, owner=owner, project=project)
        version = db.get(StudioAppVersion, vid)
        version.grading_manifest_json = None
        version.grading_manifest_hash = None
        db.commit()

    # Non-owner cannot register (learner token).
    r = await client.post(f"/api/v1/studio/projects/{pid}/app/versions/{vid}/grading-manifest",
                          json=_manifest(), headers={"Authorization": "Bearer invalid"})
    assert r.status_code == 401

    r = await client.post(f"/api/v1/studio/projects/{pid}/app/versions/{vid}/grading-manifest",
                          json=_manifest(), headers=headers)
    assert r.status_code == 200, r.text

    r = await client.post(f"/api/v1/studio/projects/{pid}/app/publish", headers=headers)
    share = r.json()["share_token"]

    r = await client.post(f"/api/v1/studio/projects/{pid}/app/attempt-token", json={}, headers=headers)
    cap = r.json()["attempt_token"]

    r = await client.post(f"/api/v1/studio/public/apps/{share}/attempts/graded",
                          json=_graded_payload(),
                          headers={**headers, "X-Attempt-Token": cap})
    assert r.status_code == 200, r.text
    assert r.json()["verification"] == "server_graded"
    assert r.json()["server_score"] == 8
    assert "KEY-CORRECT-1" not in r.text
