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


def test_failed_build_diagnostic_persisted_and_reused_in_repair_context():
    # Slice A/B (M6-1): a runtime failure's sanitized excerpt is stored in
    # the durable studio_error message; the next repair job's bounded
    # conversation context then contains it, marked untrusted — and a
    # later success supersedes it (no stale failure in context).
    captured: list = []
    with SessionLocal() as db:
        owner, project = _make_project(db)
        first = _make_job(db, project, owner, "Build a crashing game")
        from app.services.builder.types import BuildOutcome

        class CrashingExecutor(MockExecutor):
            name = "fake-crashing"

            def execute(self, request):  # test double
                return BuildOutcome(
                    ok=False,
                    errors=["runtime verification failed: runtime_root_nonempty"],
                    error_code="smoke_failed",
                    smoke_checks={
                        "index_html": True,
                        "runtime_load": True,
                        "runtime_root_nonempty": False,
                        "runtime_no_page_errors": True,
                    },
                    runtime_diagnostic="Uncaught Error: boom-persist",
                    executor="fake-crashing",
                )

        import app.services.builder.service as svc

        responses = iter([
            _call("write_file", {"path": "src/App.tsx", "content": "export default () => null;"}),
            _call("run_build", {}),
            _call("finish", {"summary": "should not succeed"}),
        ])

        def _complete(messages, tools):
            return next(responses, _call("finish", {"summary": "gave up"}))

        # Failure happens inside the agent's run_build tool (its executor),
        # so finish is rejected and the service build fails closed.
        agent1 = BuilderAgent(
            complete_fn=_complete, executor=CrashingExecutor(), max_steps=6
        )
        outcome1 = svc.execute_app_job(
            db, first, project, owner, "Build a crashing game", agent=agent1
        )
        # The agent exhausts steps after its rejected finish; the job fails
        # closed either way (the persisted diagnostic is what matters here).
        assert outcome1.kind == "error"
        assert outcome1.error_code in {"smoke_failed", "build_failed"}

        # Persisted on the studio_error chat row (durable, reload-safe).
        from sqlalchemy import select as _select

        from app.models.chat import ChatHistory

        err = db.scalar(
            _select(ChatHistory).where(
                ChatHistory.session_id == project.chat_session_id,
                ChatHistory.kind == "studio_error",
            )
        )
        assert err is not None
        assert "boom-persist" in err.text
        assert "runtime_root_nonempty" in err.text
        assert outcome1.build["runtime_diagnostic"] == "Uncaught Error: boom-persist"
        # Directly-executed test jobs bypass the job service lifecycle that
        # normally clears active_key; finalize before the repair job.
        first.status = "failed"
        first.active_key = None
        db.commit()

        # Repair job: prior diagnostic reaches the builder as untrusted
        # context, before the current request.
        second = _make_job(db, project, owner, "fix it")
        agent2 = _capturing_agent(captured)
        outcome2 = svc.execute_app_job(
            db, second, project, owner, "fix it", agent=agent2
        )
        assert outcome2.kind == "artifact", outcome2.error_code
        finalize_test_job(db, second)
        project_id, owner_id = project.id, owner.id

    content = _user_content(captured)
    assert "boom-persist" in content
    assert "[untrusted build output]" in content
    assert content.index("boom-persist") < content.index("Request: fix it")

    # After the successful repair build, a third job's context no longer
    # carries the failure as its latest-error antecedent: the persisted
    # studio_artifact success message is the newest agent outcome.
    captured3: list = []
    with SessionLocal() as db:
        project = db.get(StudioProject, project_id)
        owner = db.get(User, owner_id)
        third = _make_job(db, project, owner, "add levels")
        agent3 = _capturing_agent(captured3)
        outcome3 = builder_service.execute_app_job(
            db, third, project, owner, "add levels", agent=agent3
        )
        assert outcome3.kind == "artifact", outcome3.error_code
        finalize_test_job(db, third)
    content3 = _user_content(captured3)
    # The older error row may still appear deeper in the 12-message window
    # as history, but the *latest* agent outcome is the success summary.
    assert "Built the application" in content3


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
