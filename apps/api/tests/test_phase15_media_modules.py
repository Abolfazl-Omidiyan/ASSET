"""Phase 15: listening + reading module types for the Content Library.

``listening`` modules are curated by the listening agent directly from the
verified public-domain audio catalog — deterministic, auditable, zero LLM cost,
never the same track twice while catalog alternatives remain. ``reading``
modules flow through the normal Planner → Generator → Verifier pipeline (faked
here; real-pipeline behaviour is covered elsewhere).

Generation is exercised through the canonical AI Studio conversation flow
(project + stream), which is the single remaining generation entrypoint.
"""

from __future__ import annotations

import pytest

from app.agents import planner
from app.agents.orchestrator import PipelineOutcome
from app.agents.planner import ModulePlan
from app.agents.verifier import VerificationResult
from app.schemas.agent import AgentPayload, Question
from app.schemas.requirements import GenerationBrief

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


async def _studio_generate_module(
    client, headers, *, prompt: str, module_type: str, level: str, monkeypatch, build_fake=None
):
    """Generate via the canonical Studio conversation; return owner module JSON."""
    from app.agents import orchestrator as orch

    brief = GenerationBrief(
        title="Studio media module",
        original_request=prompt,
        proficiency_level=level,
        module_type=module_type,
        status="ready",
    )
    monkeypatch.setattr(planner, "analyze_requirements", lambda **_: brief)
    if build_fake is not None:
        monkeypatch.setattr(orch, "build_module", build_fake)

    proj = await client.post(
        f"{API}/studio/projects", headers=headers, json={"title": prompt[:40]}
    )
    assert proj.status_code == 201, proj.text
    project_id = proj.json()["id"]
    res = await client.post(
        f"{API}/studio/projects/{project_id}/stream",
        headers=headers,
        json={"text": prompt},
    )
    assert res.status_code == 200, res.text
    after = await client.get(f"{API}/studio/projects/{project_id}", headers=headers)
    assert after.status_code == 200, after.text
    module_id = after.json()["content_module_id"]
    assert module_id is not None
    got = await client.get(f"{API}/content/{module_id}", headers=headers)
    assert got.status_code == 200, got.text
    return got.json()


async def test_reading_module_flows_through_pipeline(
    client, teacher_headers, monkeypatch
):
    captured: dict = {}

    def fake_build_module(*, prompt, level, module_type, on_step=None, **kwargs):
        captured["module_type"] = module_type
        return _reading_outcome()

    data = await _studio_generate_module(
        client,
        teacher_headers,
        prompt="Create a reading about café culture in Cairo",
        module_type="reading",
        level="Intermediate",
        monkeypatch=monkeypatch,
        build_fake=fake_build_module,
    )
    assert captured["module_type"] == "reading"
    assert data["module_type"] == "reading"
    assert "Cairo" in (data["body"] or "")
    assert len(data["questions"]) == 4
    assert data["questions"][0]["answer"]  # teachers see the answer key


async def test_listening_module_curated_deterministically(client, teacher_headers, monkeypatch):
    data = await _studio_generate_module(
        client,
        teacher_headers,
        prompt="Make a listening module",
        module_type="listening",
        level="Beginner",
        monkeypatch=monkeypatch,
    )
    assert data["module_type"] == "listening"
    # Direct mp3 URL from the HEAD-verified archive.org catalog becomes the body.
    assert data["body"].startswith("https://archive.org/download/")
    assert data["confidence"] == 0.99  # not an LLM guess
    assert all(q["skill"] == "Listening" for q in data["questions"])
    assert len(data["questions"]) == 3
    assert all(q["explanation"] for q in data["questions"])

    second = await _studio_generate_module(
        client,
        teacher_headers,
        prompt="Another listening module",
        module_type="listening",
        level="Beginner",
        monkeypatch=monkeypatch,
    )
    # No track repeats while catalogue alternatives remain.
    assert second["body"] != data["body"]


async def test_listening_module_respects_track_named_in_brief(client, teacher_headers, monkeypatch):
    data = await _studio_generate_module(
        client,
        teacher_headers,
        prompt="Build a listening module about the hare and the tortoise",
        module_type="listening",
        level="Beginner",
        monkeypatch=monkeypatch,
    )
    assert data["title"] == "The Hare and the Tortoise"
    assert "fables_05_17" in (data["body"] or "")


async def test_listening_module_learner_payload_hides_answers(
    client, teacher_headers, learner_token, monkeypatch
):
    data = await _studio_generate_module(
        client,
        teacher_headers,
        prompt="listening module please",
        module_type="listening",
        level="Beginner",
        monkeypatch=monkeypatch,
    )
    module_id = data["id"]
    pub = await client.post(
        f"{API}/content/{module_id}/status",
        json={"status": "published"},
        headers=teacher_headers,
    )
    assert pub.status_code == 200, pub.text

    seen = await client.get(
        f"{API}/content/{module_id}", headers={"Authorization": f"Bearer {learner_token}"}
    )
    assert seen.status_code == 200, seen.text
    for q in seen.json()["questions"]:
        assert q["answer"] is None
        assert q["explanation"] is None
