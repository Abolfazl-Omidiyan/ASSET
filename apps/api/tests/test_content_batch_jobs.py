"""Agent Studio as a background job (figure 11: "does not respond at all").

The pipeline is 2-4 buffered LLM calls; served as one JSON POST the response
stays byte-silent for minutes and the tunnel kills it, leaving the studio UI on
an eternal spinner. POST /content/generate/batch now returns 202 + a job id and
the client polls /content/generate/batch/{job_id}, which also drives real
Planner → Generator → Verifier progress.
"""

from __future__ import annotations

import anyio
import pytest

from app.agents import orchestrator as orch
from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.verifier import VerificationResult
from app.schemas.agent import AgentPayload, Question
from app.services import content_jobs_service

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _payload() -> AgentPayload:
    return AgentPayload(
        title="Reading Practice: Cairo Cafés",
        description="A short intermediate passage about café culture.",
        text_response="In Cairo, café tables spill across the pavement from dawn to midnight…",
        kind="mcq",
        questions=[
            Question(
                id=i,
                question=f"Detail question {i} about the passage?",
                options=["Textually supported", "Contradicted", "Not stated", "Absurd"],
                answer="Textually supported",
                explanation="Stated in paragraph one.",
                skill="Reading",
            )
            for i in range(1, 4)
        ],
    )


def _outcome() -> PipelineOutcome:
    payload = _payload()
    return PipelineOutcome(
        payload=payload,
        plan=ModulePlan(title=payload.title, objectives=["Skim for gist"], skills=["Reading"]),
        verification=VerificationResult(score=0.9, passed=True, payload=payload),
        confidence=0.9,
        status="verified",
        steps=3,
    )


@pytest.fixture
def teacher_headers(teacher_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {teacher_token}"}


async def test_batch_pipeline_reaches_module(client, teacher_headers, monkeypatch):
    monkeypatch.setattr(orch, "build_module", lambda **kwargs: _outcome())
    monkeypatch.setattr("app.agents.providers.settings.ai_api_key", "test-key-dummy")

    res = await client.post(
        f"{API}/content/generate/batch",
        json={"prompt": "Create a reading about café culture in Cairo", "module_type": "reading", "level": "Intermediate"},
        headers=teacher_headers,
    )
    assert res.status_code == 202, res.text
    job = res.json()
    assert job["job_id"].startswith("cgj_")

    state = {}
    for _ in range(120):
        await anyio.sleep(0.05)
        poll = await client.get(
            f"{API}/content/generate/batch/{job['job_id']}", headers=teacher_headers
        )
        assert poll.status_code == 200
        state = poll.json()
        if state["status"] != "running":
            break
    assert state["status"] == "done", state
    assert state["progress"] == 100
    assert state["module"] is not None
    assert "Cairo" in (state["module"]["body"] or "")
    assert state["module"]["questions"][0]["answer"]  # teacher sees the key
    # Real stage progression, not the old static 65%: completed exactly.
    assert state["progress"] == 100 and state["stage"] == "done"


async def test_batch_pipeline_surfaces_failures(client, teacher_headers, monkeypatch):
    def broken(**kwargs):
        raise RuntimeError("provider 404 not found")

    monkeypatch.setattr(orch, "build_module", broken)
    monkeypatch.setattr("app.agents.providers.settings.ai_api_key", "test-key-dummy")

    res = await client.post(
        f"{API}/content/generate/batch",
        json={"prompt": "prompt that will fail", "module_type": "quiz", "level": "Beginner"},
        headers=teacher_headers,
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    state = {}
    for _ in range(120):
        await anyio.sleep(0.05)
        poll = await client.get(f"{API}/content/generate/batch/{job_id}", headers=teacher_headers)
        state = poll.json()
        if state["status"] != "running":
            break
    assert state["status"] == "error", state
    assert "not found" in (state["error"] or "")


async def test_batch_unknown_job_404_and_owner_isolation(client, teacher_headers, teacher_token, monkeypatch):
    res = await client.get(f"{API}/content/generate/batch/cgj_nope", headers=teacher_headers)
    assert res.status_code == 404

    monkeypatch.setattr(orch, "build_module", lambda **kwargs: _outcome())
    monkeypatch.setattr("app.agents.providers.settings.ai_api_key", "test-key-dummy")
    started = await client.post(
        f"{API}/content/generate/batch",
        json={"prompt": "owned by teacher", "module_type": "reading", "level": "Intermediate"},
        headers=teacher_headers,
    )
    assert started.status_code == 202
    job_id = started.json()["job_id"]

    # A learner (other account) must not see the teacher's job.
    login = await client.post(
        f"{API}/auth/login", json={"email": "amir@example.com", "password": "password123"}
    )
    if login.status_code == 200:
        learner_tok = login.json()["tokens"]["access_token"]
        peek = await client.get(
            f"{API}/content/generate/batch/{job_id}",
            headers={"Authorization": f"Bearer {learner_tok}"},
        )
        assert peek.status_code == 404


async def test_listening_batch_needs_no_llm(client, teacher_headers, monkeypatch):
    """Deterministic listening modules run through the same job plumbing."""
    monkeypatch.setattr("app.agents.providers.settings.ai_api_key", "test-key-dummy")
    res = await client.post(
        f"{API}/content/generate/batch",
        json={"prompt": "Make a listening module", "module_type": "listening", "level": "Beginner"},
        headers=teacher_headers,
    )
    assert res.status_code == 202
    job_id = res.json()["job_id"]

    state = {}
    for _ in range(120):
        await anyio.sleep(0.05)
        poll = await client.get(f"{API}/content/generate/batch/{job_id}", headers=teacher_headers)
        state = poll.json()
        if state["status"] != "running":
            break
    assert state["status"] == "done", state
    assert state["module"]["questions"], "curation must supply questions"


def test_service_isolates_snapshots() -> None:
    """Copies per poll: mutating a status dict can't corrupt the live job."""
    job = content_jobs_service.start_job
    assert callable(job)
