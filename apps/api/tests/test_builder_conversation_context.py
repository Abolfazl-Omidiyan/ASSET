"""Builder conversation-history context (Phase 2).

The bounded prior conversation of the same project is passed to the
builder agent so follow-ups keep their antecedents. Offline only: the
provider is faked at the complete_fn / FunctionModel boundary and builds
run on the mock executor.
"""

from __future__ import annotations

import os

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from app.db.session import SessionLocal
from app.models.studio_job import StudioJob
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import chat_service
from app.services.builder import service as builder_service
from app.services.builder.agent import BuilderAgent
from app.services.builder.mock_executor import MockExecutor
from tests.test_studio_builder_github import finalize_test_job

pytestmark = pytest.mark.anyio


def _make_project(db, *, session_id=None):
    owner = User(
        name="ctx owner",
        email=f"ctx-{os.urandom(4).hex()}@test.io",
        role="teacher",
        password_hash="x",
    )
    db.add(owner)
    db.commit()
    project = StudioProject(
        owner_id=owner.id,
        chat_session_id=session_id or f"ctx-{os.urandom(6).hex()}",
        title="Context test",
        status="draft",
        kind="app",
    )
    db.add(project)
    db.commit()
    return owner, project


def _add(db, project, owner, text, *, sender="user", session_id=None):
    return chat_service.add_message(
        db, owner.id, session_id or project.chat_session_id, sender, text
    )


def _make_job(db, project, owner, text):
    message = chat_service.add_message(
        db, owner.id, project.chat_session_id, "user", text, commit=False
    )
    job = StudioJob(
        id=f"sj_{os.urandom(10).hex()}",
        project_id=project.id,
        owner_id=owner.id,
        user_message_id=message.id,
        job_type="app_create" if project.current_app_version_id is None else "app_edit",
        status="queued",
        idempotency_key=f"ctx-{os.urandom(4).hex()}",
        active_key=project.id,
        base_version_id=project.current_app_version_id,
        attempt_count=0,
    )
    db.add(job)
    db.commit()
    return job


def _call(name, args):
    return {"content": None, "tool_calls": [{"name": name, "args": args}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def _happy_responses():
    return [
        _call("write_file", {"path": "src/App.tsx", "content": "export default () => <p>Game</p>;"}),
        _call("run_build", {}),
        _call("finish", {"summary": "done"}),
    ]


def _capturing_agent(captured, **kwargs):
    responses = iter(_happy_responses())

    def complete(messages, tools):
        if not captured:
            captured.append([dict(m) for m in messages])
        return next(responses)

    return BuilderAgent(complete_fn=complete, executor=MockExecutor(), **kwargs)


def _user_content(captured) -> str:
    msgs = captured[0]
    return next(m["content"] for m in msgs if m["role"] == "user")


def _context_segment(content: str) -> str:
    return content.split("Request:", 1)[0]


def test_earlier_requirements_reach_builder_current_excluded():
    captured: list = []
    with SessionLocal() as db:
        owner, project = _make_project(db)
        _add(db, project, owner, "Build a platform game")
        _add(db, project, owner, "Built the platform game.", sender="agent")
        _add(db, project, owner, "Add three difficulty levels")
        job = _make_job(db, project, owner, "Make them faster")
        agent = _capturing_agent(captured)
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Make them faster", agent=agent
        )
        assert outcome.kind == "artifact", outcome.error_code
        finalize_test_job(db, job)

    content = _user_content(captured)
    context = _context_segment(content)
    assert "Prior conversation" in context
    assert "Build a platform game" in context
    assert "Add three difficulty levels" in context
    # Chronological: game request before difficulty request.
    assert context.index("Build a platform game") < context.index(
        "Add three difficulty levels"
    )
    # Current message excluded from context; it is the Request itself.
    assert "Make them faster" not in context
    assert "Request: Make them faster" in content


def test_history_is_chronological_and_count_bounded():
    captured: list = []
    with SessionLocal() as db:
        owner, project = _make_project(db)
        for i in range(1, 16):
            _add(db, project, owner, f"REQ{i:02d}")
        job = _make_job(db, project, owner, "now please")
        agent = _capturing_agent(captured)
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "now please", agent=agent
        )
        assert outcome.kind == "artifact", outcome.error_code
        finalize_test_job(db, job)

    context = _context_segment(_user_content(captured))
    # Only the latest 12 prior messages (REQ04..REQ15), oldest dropped.
    assert "REQ03" not in context
    positions = [context.index(f"REQ{i:02d}") for i in range(4, 16)]
    assert positions == sorted(positions)


def test_history_character_limits_apply():
    captured: list = []
    labels = ["MARKERONE", "MARKERTWO", "MARKERTHREE", "MARKERFOUR", "MARKERFIVE"]
    with SessionLocal() as db:
        owner, project = _make_project(db)
        for label in labels:
            _add(db, project, owner, label + "x" * 2000)
        job = _make_job(db, project, owner, "continue")
        agent = _capturing_agent(captured)
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "continue", agent=agent
        )
        assert outcome.kind == "artifact", outcome.error_code
        finalize_test_job(db, job)

    context = _context_segment(_user_content(captured))
    # Total context bounded (6000 chars + header/labels); newest retained.
    assert len(context) <= 6600
    assert "MARKERFIVE" in context
    assert "MARKERONE" not in context


def test_only_authorized_project_history_is_loaded():
    captured: list = []
    with SessionLocal() as db:
        owner, project = _make_project(db)
        _add(db, project, owner, "OWNPRIOR")
        # Same owner, different session: must not leak into this project.
        _add(db, project, owner, "OTHERSESSIONSECRET", session_id="other-session")
        # Different owner, same session string: must not leak either.
        other = User(
            name="other",
            email=f"ctx-other-{os.urandom(4).hex()}@test.io",
            role="teacher",
            password_hash="x",
        )
        db.add(other)
        db.commit()
        chat_service.add_message(
            db, other.id, project.chat_session_id, "user", "OTHEROWNERSECRET"
        )
        job = _make_job(db, project, owner, "continue please")
        agent = _capturing_agent(captured)
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "continue please", agent=agent
        )
        assert outcome.kind == "artifact", outcome.error_code
        finalize_test_job(db, job)

    context = _context_segment(_user_content(captured))
    assert "OWNPRIOR" in context
    assert "OTHERSESSIONSECRET" not in context
    assert "OTHEROWNERSECRET" not in context


def test_empty_history_preserves_legacy_prompt():
    captured: list = []
    with SessionLocal() as db:
        owner, project = _make_project(db)
        job = _make_job(db, project, owner, "Build something fresh")
        agent = _capturing_agent(captured)
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Build something fresh", agent=agent
        )
        assert outcome.kind == "artifact", outcome.error_code
        finalize_test_job(db, job)

    content = _user_content(captured)
    assert content.startswith("Request: Build something fresh")
    assert "Prior conversation" not in content


def test_pydantic_transport_receives_equivalent_context():
    seen: dict = {}
    script = [
        ModelResponse(parts=[ToolCallPart("write_file", {"path": "src/App.tsx", "content": "export default () => <p>G</p>;"})]),
        ModelResponse(parts=[ToolCallPart("run_build", {})]),
        ModelResponse(parts=[ToolCallPart("finish", {"summary": "done"})]),
        ModelResponse(parts=[TextPart("ok")]),
    ]
    state = {"i": 0}

    def handler(messages, info):
        if "dump" not in seen:
            seen["dump"] = repr(messages)
        resp = script[min(state["i"], len(script) - 1)]
        state["i"] += 1
        return resp

    with SessionLocal() as db:
        owner, project = _make_project(db)
        _add(db, project, owner, "Build a platform game with three levels")
        job = _make_job(db, project, owner, "Make them faster")
        agent = BuilderAgent(
            executor=MockExecutor(), transport="pydantic_ai",
            pydantic_model=FunctionModel(handler),
        )
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Make them faster", agent=agent
        )
        assert outcome.kind == "artifact", outcome.error_code
        finalize_test_job(db, job)

    assert "Build a platform game with three levels" in seen["dump"]
    assert "Make them faster" in seen["dump"]
    assert "Prior conversation" in seen["dump"]


def test_legacy_signature_agent_without_context_param_still_works():
    captured_kwargs: dict = {}

    class StrictAgent:
        def run(self, *, base_files, user_text, job_id, project_id, owner_id):
            captured_kwargs.update(
                base_files=base_files, user_text=user_text, job_id=job_id,
                project_id=project_id, owner_id=owner_id,
            )
            inner = BuilderAgent(
                complete_fn=lambda m, t: _happy_responses().pop(0)
                if False else _strict_complete(m),
                executor=MockExecutor(),
            )
            return inner.run(
                base_files=base_files, user_text=user_text,
                job_id=job_id, project_id=project_id, owner_id=owner_id,
            )

    responses = iter(_happy_responses())

    def _strict_complete(messages):
        return next(responses)

    with SessionLocal() as db:
        owner, project = _make_project(db)
        _add(db, project, owner, "Build a platform game")
        job = _make_job(db, project, owner, "Make them faster")
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "Make them faster", agent=StrictAgent()
        )
        assert outcome.kind == "artifact", outcome.error_code
        finalize_test_job(db, job)

    # Service must not pass conversation_context to a legacy-signature agent.
    assert "conversation_context" not in captured_kwargs


def test_step_cap_still_enforced_with_context_present():
    def complete(messages, tools):
        return _call("list_files", {})

    with SessionLocal() as db:
        owner, project = _make_project(db)
        _add(db, project, owner, "Build a platform game")
        job = _make_job(db, project, owner, "keep listing")
        agent = BuilderAgent(
            complete_fn=complete, executor=MockExecutor(), max_steps=2, max_builds=10
        )
        outcome = builder_service.execute_app_job(
            db, job, project, owner, "keep listing", agent=agent
        )
        assert outcome.kind == "error"
        assert outcome.error_code == "build_failed"
