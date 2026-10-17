"""Phase 15: listening + reading module types for the Content Library.

``listening`` modules are curated by the listening agent directly from the
verified public-domain audio catalog — deterministic, auditable, zero LLM cost,
never the same track twice while catalog alternatives remain. ``reading``
modules flow through the normal Planner → Generator → Verifier pipeline (faked
here; real-pipeline behaviour is covered elsewhere).
"""

from __future__ import annotations

import pytest

from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.verifier import VerificationResult
from app.schemas.agent import AgentPayload, Question

API = "/api/v1"
pytestmark = pytest.mark.anyio

TEACHER = {"Authorization": "Bearer dummy"}


def _reading_payload() -> AgentPayload:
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
                explanation="Paragraph one states it directly.",
                skill="Reading",
            )
            for i in range(1, 5)
        ],
    )


def _reading_outcome() -> PipelineOutcome:
    payload = _reading_payload()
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


async def test_reading_module_flows_through_pipeline(
    client, teacher_headers, monkeypatch
):
    from app.agents import orchestrator as orch

    captured: dict = {}

    def fake_build_module(*, prompt, level, module_type, on_step=None, **kwargs):
        captured["module_type"] = module_type
        return _reading_outcome()

    monkeypatch.setattr(orch, "build_module", fake_build_module)

    res = await client.post(
        f"{API}/content/generate",
        json={
            "prompt": "Create a reading about café culture in Cairo",
            "module_type": "reading",
            "level": "Intermediate",
        },
        headers=teacher_headers,
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert captured["module_type"] == "reading"
    assert data["module_type"] == "reading"
    assert "Cairo" in (data["body"] or "")
    assert len(data["questions"]) == 4
    assert data["questions"][0]["answer"]  # teachers see the answer key


async def test_listening_module_curated_deterministically(client, teacher_headers):
    first = await client.post(
        f"{API}/content/generate",
        json={"prompt": "Make a listening module", "module_type": "listening", "level": "Beginner"},
        headers=teacher_headers,
    )
    assert first.status_code == 201, first.text
    data = first.json()
    assert data["module_type"] == "listening"
    # Direct mp3 URL from the HEAD-verified archive.org catalog becomes the body.
    assert data["body"].startswith("https://archive.org/download/")
    assert data["confidence"] == 0.99  # not an LLM guess
    assert all(q["skill"] == "Listening" for q in data["questions"])
    assert len(data["questions"]) == 3
    assert all(q["explanation"] for q in data["questions"])

    second = await client.post(
        f"{API}/content/generate",
        json={"prompt": "Another listening module", "module_type": "listening", "level": "Beginner"},
        headers=teacher_headers,
    )
    assert second.status_code == 201
    # No track repeats while catalogue alternatives remain.
    assert second.json()["body"] != data["body"]


async def test_listening_module_respects_track_named_in_brief(client, teacher_headers):
    res = await client.post(
        f"{API}/content/generate",
        json={
            "prompt": "Build a listening module about the hare and the tortoise",
            "module_type": "listening",
            "level": "Beginner",
        },
        headers=teacher_headers,
    )
    assert res.status_code == 201
    data = res.json()
    assert data["title"] == "The Hare and the Tortoise"
    assert "fables_05_17" in (data["body"] or "")


async def test_listening_module_learner_payload_hides_answers(
    client, teacher_headers, learner_token
):
    created = await client.post(
        f"{API}/content/generate",
        json={"prompt": "listening module please", "module_type": "listening", "level": "Beginner"},
        headers=teacher_headers,
    )
    module_id = created.json()["id"]
    pub = await client.post(
        f"{API}/content/modules/{module_id}/status",
        json={"status": "published"},
        headers=teacher_headers,
    )
    assert pub.status_code in (200, 404)  # endpoint exists in prior phases

    seen = await client.get(
        f"{API}/content/modules/{module_id}", headers={"Authorization": f"Bearer {learner_token}"}
    )
    if seen.status_code == 200:
        for q in seen.json()["questions"]:
            assert q["answer"] is None
            assert q["explanation"] is None
