"""Integration tests for ContentJob lifecycle with mocked generation."""
from __future__ import annotations

import time
from unittest.mock import patch

from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.verifier import VerificationResult
from app.schemas.agent import AgentPayload
from app.services import content_jobs_service


def _fake_outcome(module_type):
    art_type = {"mini_app": "mini_app", "flashcard": "flashcard", "game": "game", "quiz": "quiz", "exam": "exam"}[module_type]
    payload = AgentPayload(title="T", text_response="body", questions=[{"id":1,"question":"q","options":["a"],"answer":"a","explanation":"e","skill":"s"}], artifact={"type": art_type, "title": "T"})
    plan = ModulePlan(title="T")
    ver = VerificationResult(score=0.9, passed=True, issues=[], repaired=False, payload=payload)
    return PipelineOutcome(payload=payload, plan=plan, verification=ver, confidence=0.9, status="verified", issues=[], steps=1)

def test_job_completes_for_all_formats():
    for mt in ["mini_app", "flashcard", "game", "quiz"]:
        with patch("app.agents.orchestrator.build_module", return_value=_fake_outcome(mt)):
            snap = content_jobs_service.start_job(teacher_id=1, prompt="p", level="Intermediate", module_type=mt)
            job_id = snap["job_id"]
            # wait
            for _ in range(50):
                st = content_jobs_service.job_status(job_id, 1)
                if st and st["status"] in ("done", "error"):
                    break
                time.sleep(0.1)
            st = content_jobs_service.job_status(job_id, 1)
            assert st["status"] == "done", (mt, st)
            assert st["module_id"] is not None

def test_job_passes_selected_game_type_to_pipeline(monkeypatch):
    seen: dict[str, str | None] = {}

    def fake_build_module(**kwargs):
        seen["game_type"] = kwargs.get("game_type")
        return _fake_outcome("game")

    monkeypatch.setattr("app.agents.orchestrator.build_module", fake_build_module)
    snap = content_jobs_service.start_job(
        teacher_id=1,
        prompt="matching game",
        level="Intermediate",
        module_type="game",
        game_type="vocab.word_matching",
    )
    job_id = snap["job_id"]
    for _ in range(50):
        st = content_jobs_service.job_status(job_id, 1)
        if st and st["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    st = content_jobs_service.job_status(job_id, 1)
    assert st["status"] == "done", st
    assert seen["game_type"] == "vocab.word_matching"


def test_job_fails_on_missing_artifact():
    bad = _fake_outcome("quiz")
    bad.payload.artifact = None
    with patch("app.agents.orchestrator.build_module", return_value=bad):
        snap = content_jobs_service.start_job(teacher_id=1, prompt="p", level="Intermediate", module_type="quiz")
        job_id = snap["job_id"]
        for _ in range(50):
            st = content_jobs_service.job_status(job_id, 1)
            if st and st["status"] in ("done", "error"):
                break
            time.sleep(0.1)
        st = content_jobs_service.job_status(job_id, 1)
        assert st["status"] == "error"


def test_job_empty_draft_has_teacher_friendly_error():
    bad = _fake_outcome("quiz")
    bad.payload.questions = []
    with patch("app.agents.orchestrator.build_module", return_value=bad):
        snap = content_jobs_service.start_job(teacher_id=1, prompt="p", level="Intermediate", module_type="quiz")
        job_id = snap["job_id"]
        for _ in range(50):
            st = content_jobs_service.job_status(job_id, 1)
            if st and st["status"] in ("done", "error"):
                break
            time.sleep(0.1)
        st = content_jobs_service.job_status(job_id, 1)
        assert st["status"] == "error"
        # No raw "ValueError:" / internal wording leaked to the teacher.
        assert st["error"]
        assert "ValueError" not in st["error"]
        assert "treating as failure" not in st["error"].lower()
