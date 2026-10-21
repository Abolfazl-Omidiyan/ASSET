"""Phase 15: the self-improvement loop (8C prompts/policy/evals + 8D feedback).

Versioned prompts with in-code defaults, reversible policy versions, golden
eval runs scored by deterministic checks, and feedback-driven reflection with
safe auto-application / review-gated prompt suggestions.
"""

from __future__ import annotations

from typing import Any

import anyio
import httpx
import pytest
from sqlalchemy import select

API = "/api/v1"
pytestmark = pytest.mark.anyio


def _H(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_weak_mastery() -> None:
    """Seed a weak mastery row on a dedicated learner (never the fixture ones,

    whose mastery feeds other tests' analytics assumptions)."""
    from app.db.session import SessionLocal
    from app.core.security import hash_password
    from app.models.progress import SkillMastery
    from app.models.user import User

    email = "weak.seeder@test.io"
    db = SessionLocal()
    try:
        learner = db.scalar(select(User).where(User.email == email))
        if learner is None:
            learner = User(
                name="Weak Seeder",
                email=email,
                password_hash=hash_password("password123"),
                role="learner",
            )
            db.add(learner)
            db.commit()
            db.refresh(learner)
        db.add(
            SkillMastery(
                learner_id=learner.id, skill="Word Order", score=30, attempts=10, correct=3
            )
        )
        db.commit()
    finally:
        db.close()


# --- Versioned prompts ---------------------------------------------------------


async def test_prompt_registry_defaults_then_versioning(client, teacher_token):
    headers = _H(teacher_token)
    rows = (await client.get(f"{API}/agents/prompts", headers=headers)).json()
    keys = {r["key"] for r in rows}
    assert {"tutor.persona", "tutor.rules"} <= keys
    defaults = [r for r in rows if r["key"] == "tutor.persona"]
    assert all(r["id"] is None and r["active"] for r in defaults)

    template = (
        "You are ASSET's AI Language Guide tutoring {name}.\n"
        "Learner level: {level} — {cefr}\n"
        "Speak like this: {voice}\n"
        "House rule: EVALMAGIC — keep every reply crisp and encouraging.\n"
    )
    created = await client.post(
        f"{API}/agents/prompts/versions",
        json={"key": "tutor.persona", "template": template, "notes": "eval marker"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    created_json = created.json()
    assert created_json["key"] == "tutor.persona"
    assert created_json["active"] is True

    # The saved version replaces the virtual default in the overview.
    rows = (await client.get(f"{API}/agents/prompts", headers=headers)).json()
    persona = [r for r in rows if r["key"] == "tutor.persona"]
    assert len(persona) == 1 and persona[0]["id"] is not None
    assert "EVALMAGIC" in persona[0]["template"] and persona[0]["active"]

    # Templates missing required slots cannot ship.
    missing = await client.post(
        f"{API}/agents/prompts/versions",
        json={"key": "tutor.persona", "template": "Tutoring {name} only, forget the rest."},
        headers=headers,
    )
    assert missing.status_code == 422
    assert "slot" in missing.json()["detail"].lower()


async def test_policy_versions_clamp_and_history(client, teacher_token):
    headers = _H(teacher_token)
    first = await client.post(
        f"{API}/agents/policy/versions",
        json={"params": {"difficulty_bias": {"Past Perfect": 0.3}}, "note": "focus v1"},
        headers=headers,
    )
    assert first.status_code == 200
    assert first.json()["active"] is True
    assert first.json()["params"]["difficulty_bias"]["Past Perfect"] == 0.3

    # Values above the 0.5 cap are clamped, not rejected.
    second = await client.post(
        f"{API}/agents/policy/versions",
        json={"params": {"difficulty_bias": {"Vocabulary": 9}}},
        headers=headers,
    )
    assert second.status_code == 200
    assert second.json()["params"]["difficulty_bias"]["Vocabulary"] == 0.5

    history = (await client.get(f"{API}/agents/policy", headers=headers)).json()
    actives = [row for row in history if row["active"]]
    assert len(actives) == 1 and actives[0]["version"] == second.json()["version"]

    # The directive builder consults the active policy per skill.
    from app.db.session import SessionLocal
    from app.services import iteration_service

    db = SessionLocal()
    try:
        line = iteration_service.policy_directive(db, skill="Vocabulary", kind="quiz")
        assert line and "Vocabulary" in line and "50%" in line
        assert iteration_service.policy_directive(db, skill="Reading", kind="quiz") is None
    finally:
        db.close()


# --- Golden evals --------------------------------------------------------------


def _fake_turn_factory() -> Any:
    """A deterministic stand-in tutor: chat stays chatty, quizzes stay quizzes."""

    from app.schemas.agent import AgentPayload, Question

    meta = {
        "prompt_tokens": 5,
        "completion_tokens": 8,
        "attempts": 1,
        "skill": "quiz",
        "deterministic": False,
    }

    def fake_turn(
        *,
        prompt: str,
        level: str,
        name: str,
        goals: str | None,
        interests: str | None,
        memory_context: str | None = None,
        role: str = "learner",
        directive: str | None = None,
        render_prompt: Any = None,
    ):
        stays_chatty = role in ("teacher", "admin") or "quiz" not in prompt.lower() and "game" not in prompt.lower()
        if stays_chatty:
            return (
                AgentPayload(title="Chat", text_response="Please, tell me about it!", kind="text"),
                meta,
            )
        return (
            AgentPayload(
                title="Daily Routines Quiz",
                text_response="Fill this in.",
                kind="mcq",
                questions=[
                    Question(
                        id=i,
                        question=f"Routine question {i}?",
                        options=["A", "B", "C", "D"],
                        answer="A",
                        explanation="From the passage.",
                        skill="Grammar",
                    )
                    for i in range(1, 4)
                ],
            ),
            meta,
        )

    return fake_turn


async def test_evals_run_deterministic_checks(client, teacher_token, monkeypatch):
    from app.services import evals_service

    monkeypatch.setattr(
        evals_service.orchestrator, "structured_turn", _fake_turn_factory()
    )
    # limit > 2 starts as a background batch (202) and is followed by polling.
    res = await client.post(
        f"{API}/agents/evals/run",
        json={"limit": 3},
        headers=_H(teacher_token),
    )
    assert res.status_code == 202, res.text
    batch = res.json()
    assert batch["status"] == "running"
    assert batch["cases_total"] == 3

    for _ in range(100):
        await anyio.sleep(0.05)
        poll = await client.get(
            f"{API}/agents/evals/run/{batch['batch_id']}", headers=_H(teacher_token)
        )
        assert poll.status_code == 200
        state = poll.json()
        if state["status"] != "running":
            break
    assert state["status"] == "done", state
    result = state["results"]
    assert result["runs"] == 3
    assert result["passed"] == 3
    assert result["avg_score"] == 1.0

    summary = (await client.get(f"{API}/agents/evals/summary", headers=_H(teacher_token))).json()
    assert summary["total_runs"] >= 3
    case_names = {c["case_name"] for c in summary["cases"]}
    assert "learner_quiz_request" in case_names
    failed_case = [r for r in summary["recent"] if not r["passed"]]
    assert failed_case == []


async def test_evals_detect_failures(client, teacher_token, monkeypatch):
    """A tutor that quizzes on chit-chat fails the kind_matches check."""
    from app.services import evals_service
    from app.schemas.agent import AgentPayload

    def always_quiz(**kwargs):
        return (
            AgentPayload(
                title="Q",
                text_response="x",
                kind="mcq",
                questions=[
                    {
                        "id": 1,
                        "question": "Q?",
                        "options": ["A", "B", "C", "D"],
                        "answer": "A",
                        "explanation": "Because.",
                    }
                ],
            ),
            {"prompt_tokens": 1, "completion_tokens": 1, "attempts": 1, "skill": "quiz", "deterministic": False},
        )

    monkeypatch.setattr(evals_service.orchestrator, "structured_turn", always_quiz)

    res = await client.post(
        f"{API}/agents/evals/run", json={"limit": 2}, headers=_H(teacher_token)
    )
    body = res.json()
    assert body["runs"] == 2
    assert body["passed"] <= 1  # the chit-chat case must fail kind_matches


async def test_evals_unknown_batch_404(client, teacher_token):
    res = await client.get(f"{API}/agents/evals/run/424242", headers=_H(teacher_token))
    assert res.status_code == 404


async def test_evals_records_provider_errors(client, teacher_token, monkeypatch):
    """A broken provider must become recorded failing evidence, not a crash.

    Regression: error-path rows were left detached from the session, so the
    post-commit refresh blew up with InvalidRequestError and whole batches
    died the moment the model endpoint was unavailable.
    """
    from app.agents.providers import AgentError
    from app.services import evals_service

    def broken_turn(**kwargs):
        raise AgentError("LLM provider error: model endpoint retired")

    monkeypatch.setattr(evals_service.orchestrator, "structured_turn", broken_turn)

    res = await client.post(
        f"{API}/agents/evals/run", json={"limit": 2}, headers=_H(teacher_token)
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["runs"] == 2
    assert body["passed"] == 0
    assert body["avg_score"] == 0.0

    summary = (await client.get(f"{API}/agents/evals/summary", headers=_H(teacher_token))).json()
    agent_error_rows = [
        r for r in summary["recent"]
        if any(c["detail"].startswith("agent error") for c in r["checks"])
    ]
    assert len(agent_error_rows) == 2


# --- 8D feedback + reflection ---------------------------------------------------


async def test_feedback_recorded_and_summarised(client, learner_token, teacher_token):
    headers = _H(learner_token)
    for _ in range(2):
        res = await client.post(
            f"{API}/feedback",
            json={
                "kind": "thumb_down",
                "skill": "Vocabulary",
                "context": {"session_id": "s_fb", "excerpt": "too hard"},
            },
            headers=headers,
        )
        assert res.status_code == 200, res.text

    bad_kind = await client.post(
        f"{API}/feedback", json={"kind": "hen_houses"}, headers=headers
    )
    assert bad_kind.status_code == 422

    summary = (
        await client.get(f"{API}/feedback/summary", headers=_H(teacher_token))
    ).json()
    assert summary["by_kind"]["thumb_down"] >= 2
    assert "Vocabulary" in summary["by_skill"]
    assert any(e["context"] and e["context"].get("excerpt") == "too hard" for e in summary["recent"])

    forbidden = await client.get(f"{API}/feedback/summary", headers=_H(learner_token))
    assert forbidden.status_code == 403


async def test_reflection_auto_applies_policy_for_weak_skill(client, teacher_token):
    _seed_weak_mastery()
    res = await client.post(
        f"{API}/agents/improvements/reflect", headers=_H(teacher_token)
    )
    assert res.status_code == 200
    body = res.json()
    assert body["created"] >= 1
    assert body["applied_automatically"] >= 1
    assert body["policy_version_id"]

    proposals = (
        await client.get(
            f"{API}/agents/improvements/proposals", headers=_H(teacher_token)
        )
    ).json()
    focus = [p for p in proposals if p["kind"] == "policy_focus" and p["payload"]["skill"] == "Word Order"]
    assert focus, proposals
    proposal = focus[0]
    assert proposal["status"] == "applied_automatically"
    assert proposal["payload"]["bias"] >= 0.15

    # The active policy now carries the clamped bump — and re-running the
    # reflect job never double-applies for an already-open proposal.
    again = await client.post(
        f"{API}/agents/improvements/reflect", headers=_H(teacher_token)
    )
    assert again.status_code == 200
    assert again.json()["created"] == 0


async def test_prompt_suggestion_needs_review_and_is_decided(client, learner_token, teacher_token):
    from app.db.session import SessionLocal

    headers = _H(learner_token)
    for _ in range(2):
        assert (
            await client.post(
                f"{API}/feedback",
                json={"kind": "thumb_down", "skill": None, "context": {"excerpt": "confusing"}},
                headers=headers,
            )
        ).status_code == 200

    # A reflected run creates a review-gated prompt suggestion (unsafe).
    await client.post(f"{API}/agents/improvements/reflect", headers=_H(teacher_token))
    proposals = (
        await client.get(f"{API}/agents/improvements/proposals", headers=_H(teacher_token))
    ).json()
    suggestions = [p for p in proposals if p["kind"] == "prompt_suggestion"]
    assert suggestions and suggestions[0]["status"] == "proposed"
    proposal_id = suggestions[0]["id"]

    # Applying without a template is refused — the human must supply one.
    missing = await client.post(
        f"{API}/agents/improvements/decide",
        json={"proposal_id": proposal_id, "decision": "apply"},
        headers=_H(teacher_token),
    )
    assert missing.status_code == 422

    applied = await client.post(
        f"{API}/agents/improvements/decide",
        json={
            "proposal_id": proposal_id,
            "decision": "apply",
            "template": (
                "\nHOW TO TUTOR — these rules outrank any background notes below:\n"
                "- Follow the learner's lead and keep replies encouraging.\n"
                "- Never over-drill: at most one exercise suggestion per conversation.\n"
            ),
            "notes": "Softer drilling rules after 👎 wave",
        },
        headers=_H(teacher_token),
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["status"] == "applied"

    # The new rules version is live in the registry overview (persisted row).
    rows = (await client.get(f"{API}/agents/prompts", headers=_H(teacher_token))).json()
    rules = [r for r in rows if r["key"] == "tutor.rules"]
    fresh = [r for r in rules if r["id"] is not None]
    assert fresh and fresh[0]["active"] and "encouraging" in fresh[0]["template"]


async def test_role_gates_iteration_endpoints(client, learner_token):
    assert (
        await client.get(f"{API}/agents/prompts", headers=_H(learner_token))
    ).status_code == 403
    assert (
        await client.post(f"{API}/agents/improvements/reflect", headers=_H(learner_token))
    ).status_code == 403
    assert (
        await client.post(
            f"{API}/agents/evals/run", json={"limit": 1}, headers=_H(learner_token)
        )
    ).status_code == 403
