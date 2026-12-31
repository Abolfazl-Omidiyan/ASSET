"""M2: builder provider interaction, classification, retries, and termination.

Everything here is deterministic and offline: providers are faked at the
``complete_fn`` / PydanticAI ``FunctionModel`` boundary and sleeps are
captured instead of performed. No real provider, VPS, or secret is contacted.
"""

from __future__ import annotations

import copy
import json
import logging
import socket
import time

import httpx
import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from sqlalchemy import select

from app.agents import llm
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.studio_app import StudioAppVersion
from app.models.studio_job import StudioJob, StudioJobEvent
from app.models.studio_project import StudioProject
from app.models.user import User
from app.services import chat_service, studio_job_service
from app.services.builder import agent as agent_mod
from app.services.builder.agent import (
    ERR_PROVIDER_INVALID_TOOL_CALL,
    BuilderAgent,
    classify_provider_failure,
)
from app.services.builder.mock_executor import MockExecutor
from app.services.builder.types import BuilderError


class _HttpFailure(Exception):
    def __init__(self, message, *, status_code=None, headers=None, request_id=None):
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        if headers is not None:
            self.headers = headers


def _minimal_files() -> dict[str, str]:
    return {
        "index.html": "<html><body></body></html>",
        "src/main.tsx": "import App from './App';",
        "src/App.tsx": "export default () => null;",
        "src/keep.txt": "keep-me",
    }


def _call(name, args=None, call_id=None):
    call = {"name": name, "args": args if args is not None else {}}
    if call_id is not None:
        call["tool_call_id"] = call_id
    return {"content": None, "tool_calls": [call], "usage": {}}


def _scripted(responses, captured=None):
    state = {"i": 0}

    def complete(messages, tools):
        if captured is not None:
            captured.append(
                {"messages": copy.deepcopy(messages), "tools": copy.deepcopy(tools)}
            )
        resp = responses[min(state["i"], len(responses) - 1)]
        state["i"] += 1
        if isinstance(resp, BaseException):
            raise resp
        return resp

    complete.calls = state
    return complete


def _run(complete, **kwargs):
    agent = BuilderAgent(complete_fn=complete, executor=MockExecutor(), **kwargs)
    return agent.run(
        base_files=_minimal_files(),
        user_text="Build a quiz app",
        job_id="job-m2",
        project_id=1,
        owner_id=1,
    )


# --- Permanent failures: classified, never retried, never JSON-fallback ------


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, "provider_auth_rejected"),
        (403, "provider_auth_rejected"),
        (404, "provider_not_found"),
        (400, "provider_request_rejected"),
    ],
)
def test_permanent_provider_failures_are_not_retried(monkeypatch, status, expected):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    calls = {"n": 0}

    def complete(messages, tools):
        calls["n"] += 1
        raise _HttpFailure(
            "provider rejected credentials secret-token-must-not-leak",
            status_code=status,
            request_id="req_perm",
        )

    agent = BuilderAgent(
        complete_fn=complete,
        executor=MockExecutor(),
        max_retries=2,
        retry_backoff_s=0.1,
        retry_budget_s=10,
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(
            base_files=_minimal_files(),
            user_text="x",
            job_id="job-perm",
            project_id=1,
            owner_id=1,
        )
    error = excinfo.value
    assert error.code == expected
    assert error.failure_category == expected
    assert calls["n"] == 1
    assert sleeps == []
    assert isinstance(error.__cause__, _HttpFailure)
    diagnostics = error.provider_diagnostics
    assert diagnostics["failure_category"] == expected
    assert diagnostics["http_status"] == status
    assert diagnostics["job_id"] == "job-perm"
    assert "secret-token-must-not-leak" not in json.dumps(diagnostics)


# --- Transient failures: bounded retries with backoff/Retry-After ------------


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (500, "provider_unavailable"),
        (502, "provider_unavailable"),
        (503, "provider_capacity"),
    ],
)
def test_5xx_retries_then_succeeds(monkeypatch, status, expected):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    monkeypatch.setattr(agent_mod.random, "uniform", lambda a, b: 1.0)
    responses = [
        _HttpFailure("upstream failed", status_code=status),
        _call("run_build"),
        _call("finish", {"summary": "done"}),
    ]
    complete = _scripted(responses)
    result = _run(complete, max_retries=1, retry_backoff_s=0.25, retry_budget_s=10)
    assert result.summary == "done"
    assert result.builds == 1
    assert complete.calls["i"] == 3
    assert len(sleeps) == 1 and sleeps[0] > 0
    assert (
        classify_provider_failure(_HttpFailure("x", status_code=status)).category
        == expected
    )


def test_backoff_is_exponential_and_jittered(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    jitter = iter([0.5, 1.5])
    monkeypatch.setattr(agent_mod.random, "uniform", lambda a, b: next(jitter))
    responses = [
        _HttpFailure("upstream 1", status_code=500),
        _HttpFailure("upstream 2", status_code=500),
        _call("run_build"),
        _call("finish", {"summary": "done"}),
    ]
    complete = _scripted(responses)
    result = _run(complete, max_retries=2, retry_backoff_s=1.0, retry_budget_s=30)
    assert result.summary == "done"
    # attempt 1: 1.0 * 0.5; attempt 2: (1.0 * 2) * 1.5
    assert sleeps == pytest.approx([0.5, 3.0])
    assert complete.calls["i"] == 4


def test_429_honors_retry_after_but_bounds_it(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    responses = [
        _HttpFailure(
            "too many requests",
            status_code=429,
            headers={"Retry-After": "99999"},
        ),
        _call("run_build"),
        _call("finish", {"summary": "done"}),
    ]
    result = _run(
        _scripted(responses),
        max_retries=1,
        retry_backoff_s=1.0,
        retry_budget_s=120,
    )
    assert result.summary == "done"
    assert len(sleeps) == 1
    assert 0 < sleeps[0] <= llm._RETRY_AFTER_CAP_S


def test_retry_exhaustion_is_bounded_and_returns_stable_error(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    monkeypatch.setattr(agent_mod.random, "uniform", lambda a, b: 1.0)
    failures = [_HttpFailure(f"down {i}", status_code=500) for i in range(3)]
    complete = _scripted(failures)
    with pytest.raises(BuilderError) as excinfo:
        _run(complete, max_retries=2, retry_backoff_s=0.01, retry_budget_s=10)
    error = excinfo.value
    assert error.code == "provider_unavailable"
    assert error.failure_category == "provider_unavailable"
    assert complete.calls["i"] == 3  # 1 initial + 2 retries
    assert len(sleeps) == 2
    assert isinstance(error.__cause__, _HttpFailure)
    assert str(error.__cause__) == "down 2"


def test_retry_time_budget_stops_before_sleeping(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    monkeypatch.setattr(agent_mod.random, "uniform", lambda a, b: 1.0)
    complete = _scripted([_HttpFailure("slow down", status_code=500)])
    with pytest.raises(BuilderError) as excinfo:
        _run(complete, max_retries=5, retry_backoff_s=10.0, retry_budget_s=1.0)
    assert excinfo.value.code == "provider_unavailable"
    assert complete.calls["i"] == 1
    assert sleeps == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (httpx.ConnectError("connection refused"), "provider_transport_error"),
        (
            socket.gaierror("getaddrinfo name resolution failed"),
            "provider_transport_error",
        ),
        (ConnectionError("network unreachable"), "provider_transport_error"),
        (httpx.ReadTimeout("timed out"), "provider_timeout"),
        (TimeoutError("timed out"), "provider_timeout"),
        (_HttpFailure("request timeout", status_code=408), "provider_timeout"),
    ],
)
def test_transport_dns_network_and_timeout_errors_are_retried(
    monkeypatch, error, expected
):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    monkeypatch.setattr(agent_mod.random, "uniform", lambda a, b: 1.0)
    info = classify_provider_failure(error)
    assert info.category == expected
    assert info.retryable is True
    responses = [error, _call("run_build"), _call("finish", {"summary": "done"})]
    complete = _scripted(responses)
    result = _run(complete, max_retries=1, retry_backoff_s=0.25, retry_budget_s=10)
    assert result.summary == "done"
    assert complete.calls["i"] == 3
    assert len(sleeps) == 1


# --- Malformed responses and invalid tool calls -------------------------------


def test_malformed_response_is_stable_and_not_retried(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    complete = _scripted([object()])  # not a mapping -> malformed response
    with pytest.raises(BuilderError) as excinfo:
        _run(complete, max_retries=2, retry_backoff_s=0.1, retry_budget_s=10)
    error = excinfo.value
    assert error.code == "provider_invalid_response"
    assert error.failure_category == "provider_invalid_response"
    assert complete.calls["i"] == 1
    assert sleeps == []
    assert classify_provider_failure(RuntimeError("malformed response")).category == (
        "provider_invalid_response"
    )


def test_invalid_tool_calls_are_bounded_classified_and_side_effect_free(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    bad = {
        "content": None,
        "tool_calls": [{"name": "definitely_not_a_tool", "args": {}}],
        "usage": {},
    }
    complete = _scripted([bad])
    with pytest.raises(BuilderError) as excinfo:
        _run(complete, max_retries=2, retry_backoff_s=0.1, retry_budget_s=10)
    error = excinfo.value
    assert error.code == ERR_PROVIDER_INVALID_TOOL_CALL
    assert error.failure_category == ERR_PROVIDER_INVALID_TOOL_CALL
    assert complete.calls["i"] == 3  # bounded malformed-response loop, not retries
    assert sleeps == []
    assert classify_provider_failure(
        RuntimeError("invalid tool arguments")
    ).category == (ERR_PROVIDER_INVALID_TOOL_CALL)


# --- Budgets, internal failures, and exception chaining -----------------------


def test_step_budget_exhaustion_has_stable_category():
    agent = BuilderAgent(
        complete_fn=_scripted([_call("list_files")]),
        executor=MockExecutor(),
        max_steps=2,
        max_builds=10,
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(
            base_files=_minimal_files(),
            user_text="x",
            job_id="job-step",
            project_id=1,
            owner_id=1,
        )
    assert excinfo.value.code == "build_failed"
    assert excinfo.value.failure_category == "budget_exhausted"


def test_token_budget_exhaustion_has_stable_category():
    response = {
        "content": None,
        "tool_calls": [{"name": "run_build", "args": {}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    with pytest.raises(BuilderError) as excinfo:
        _run(_scripted([response]), max_total_tokens=1)
    assert excinfo.value.code == "build_failed"
    assert excinfo.value.failure_category == "budget_exhausted"


def test_build_budget_exhaustion_has_stable_category():
    complete = _scripted([_call("run_build")])
    with pytest.raises(BuilderError) as excinfo:
        _run(complete, max_steps=5, max_builds=1)
    assert excinfo.value.code == "build_failed"
    assert excinfo.value.failure_category == "budget_exhausted"


def test_internal_failure_chains_cause_and_safe_diagnostics(caplog):
    malformed_usage = {
        "content": None,
        "tool_calls": [{"name": "run_build", "args": {}}],
        "usage": {"prompt_tokens": "not-an-int"},
    }
    complete = _scripted([malformed_usage])
    with (
        caplog.at_level(logging.WARNING, logger="asset.studio.builder.agent"),
        pytest.raises(BuilderError) as excinfo,
    ):
        _run(complete)
    error = excinfo.value
    assert error.code == "builder_unavailable"
    assert error.failure_category == "internal_error"
    assert isinstance(error.__cause__, ValueError)
    diagnostics = error.provider_diagnostics
    assert diagnostics["failure_category"] == "internal_error"
    assert diagnostics["exception_class"] == "ValueError"
    assert diagnostics["http_status"] is None
    records = [
        record
        for record in caplog.records
        if record.name == "asset.studio.builder.agent"
    ]
    assert records
    assert records[-1].failure_category == "internal_error"
    assert classify_provider_failure(RuntimeError("unexpected bug")).category == (
        "internal_error"
    )


# --- Retries preserve history/IDs and never duplicate tool execution ----------


def test_retry_preserves_messages_ids_and_does_not_duplicate_tools(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(agent_mod, "_sleep", sleeps.append)
    captured: list[dict] = []
    responses = [
        _call(
            "write_file",
            {"path": "src/App.tsx", "content": "export default () => <p>Hi</p>;"},
            call_id="call_write",
        ),
        _HttpFailure("temporary 503", status_code=503),
        _call("run_build", {}, call_id="call_build"),
        _call("finish", {"summary": "done"}, call_id="call_finish"),
    ]
    complete = _scripted(responses, captured=captured)
    agent = BuilderAgent(
        complete_fn=complete,
        executor=MockExecutor(),
        max_retries=1,
        retry_backoff_s=0.25,
        retry_budget_s=10,
    )
    applied: list[str] = []
    original_apply = agent._apply_tool

    def recording_apply(name, args, files, state):
        applied.append(name)
        return original_apply(name, args, files, state)

    agent._apply_tool = recording_apply  # type: ignore[method-assign]
    result = agent.run(
        base_files=_minimal_files(),
        user_text="x",
        job_id="job-retry-history",
        project_id=1,
        owner_id=1,
    )
    assert result.summary == "done"
    assert result.builds == 1
    assert "Hi" in result.files["src/App.tsx"]
    assert applied == ["write_file", "run_build", "finish"]
    assert len(captured) == 4
    # Failed call and its retry send byte-for-byte identical history/tools.
    assert captured[1] == captured[2]
    # Final request still carries exact assistant/tool IDs and ordering.
    final_messages = captured[3]["messages"]
    assistant_ids = [
        call["id"]
        for message in final_messages
        if message.get("role") == "assistant"
        for call in message.get("tool_calls") or []
    ]
    tool_ids = [
        message["tool_call_id"]
        for message in final_messages
        if message.get("role") == "tool"
    ]
    assert assistant_ids == ["call_write", "call_build"]
    assert tool_ids == ["call_write", "call_build"]
    assert len(sleeps) == 1


# --- Terminal success terminates immediately ---------------------------------


def test_terminal_success_returns_immediately_without_extra_calls():
    complete = _scripted(
        [
            _call("run_build", {}, call_id="call_build"),
            {
                "content": None,
                "tool_calls": [
                    {
                        "name": "finish",
                        "args": {"summary": "done"},
                        "tool_call_id": "call_finish",
                    },
                    {
                        "name": "write_file",
                        "args": {"path": "src/after.txt", "content": "must not run"},
                        "tool_call_id": "call_after",
                    },
                ],
                "usage": {},
            },
            _call("finish", {"summary": "should not be requested"}),
        ]
    )
    result = _run(complete)
    assert result.summary == "done"
    assert result.steps == 2
    assert complete.calls["i"] == 2
    assert "src/after.txt" not in result.files
    assert result.builds == 1


def test_pydantic_finish_ignores_trailing_tool_calls():
    calls = {"n": 0}

    def handler(messages, info):
        calls["n"] += 1
        if calls["n"] == 1:
            return ModelResponse(parts=[ToolCallPart("run_build", {})])
        return ModelResponse(
            parts=[
                ToolCallPart("finish", {"summary": "done"}),
                ToolCallPart("write_file", {"path": "src/after.txt", "content": "no"}),
            ]
        )

    agent = BuilderAgent(
        executor=MockExecutor(),
        transport="pydantic_ai",
        pydantic_model=FunctionModel(handler),
    )
    result = agent.run(
        base_files=_minimal_files(),
        user_text="x",
        job_id="job-pydantic-finish",
        project_id=1,
        owner_id=1,
    )
    assert calls["n"] == 2
    assert result.summary == "done"
    assert "src/after.txt" not in result.files
    assert result.builds == 1


# --- PydanticAI transport retries + stable exhaustion -------------------------


def test_pydantic_provider_failure_retries_then_returns_stable_error(monkeypatch):
    sleeps: list[float] = []

    async def fake_async_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(agent_mod, "_async_sleep", fake_async_sleep)
    calls = {"n": 0}

    def handler(messages, info):
        calls["n"] += 1
        raise _HttpFailure(
            "upstream unavailable", status_code=503, request_id="req_pyd"
        )

    agent = BuilderAgent(
        executor=MockExecutor(),
        transport="pydantic_ai",
        pydantic_model=FunctionModel(handler),
        max_retries=1,
        retry_backoff_s=0.01,
        retry_budget_s=10,
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(
            base_files=_minimal_files(),
            user_text="x",
            job_id="job-pyd-fail",
            project_id=1,
            owner_id=1,
        )
    error = excinfo.value
    assert error.code == "provider_capacity"
    assert error.failure_category == "provider_capacity"
    assert calls["n"] == 2
    assert len(sleeps) == 1
    assert isinstance(error.__cause__, _HttpFailure)
    assert error.provider_diagnostics["http_status"] == 503
    assert error.provider_diagnostics["provider_request_id"] == "req_pyd"


# --- Service failure mapping + durable job events + no persisted version ------


def _make_project(db):
    owner = User(
        name="m2 owner",
        email=f"m2-{int(time.time() * 1000)}-{id(db)}@test.io",
        role="teacher",
        password_hash="x",
    )
    db.add(owner)
    db.commit()
    project = StudioProject(
        owner_id=owner.id,
        chat_session_id=f"m2-{owner.id}",
        title="M2 job test",
        status="draft",
        kind="app",
    )
    db.add(project)
    db.commit()
    return owner, project


def _make_job(db, project, owner, text):
    message = chat_service.add_message(
        db,
        owner.id,
        project.chat_session_id,
        "user",
        text,
        commit=False,
    )
    job = StudioJob(
        id=f"sj_{owner.id}_{int(time.time() * 1000)}",
        project_id=project.id,
        owner_id=owner.id,
        user_message_id=message.id,
        job_type="app_create",
        status="queued",
        idempotency_key=f"m2-key-{owner.id}",
        active_key=project.id,
        base_version_id=None,
        attempt_count=0,
    )
    db.add(job)
    db.commit()
    return job


def _wait_job(job_id: str, timeout: float = 10.0) -> StudioJob:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with SessionLocal() as db:
            job = db.get(StudioJob, job_id)
            if job is not None and job.status in {
                "succeeded",
                "failed",
                "awaiting_clarification",
                "cancelled",
            }:
                return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish")


def test_failed_provider_build_emits_safe_job_events_and_no_version(
    monkeypatch, caplog
):
    secret = "secret-token-must-not-appear"

    class FailingAgent:
        def __init__(self, *args, **kwargs):
            pass

        def run(self, **kwargs):
            inner = _HttpFailure(
                f"Authorization failed with {secret}",
                status_code=401,
                request_id="req_job",
            )
            error = BuilderError(
                "provider_auth_rejected",
                "Provider call failed.",
                failure_category="provider_auth_rejected",
            )
            raise error from inner

    monkeypatch.setattr(agent_mod, "BuilderAgent", FailingAgent)
    monkeypatch.setattr(settings, "studio_builder_agent", "llm")
    with SessionLocal() as db:
        owner, project = _make_project(db)
        project_id = project.id
        job = _make_job(db, project, owner, "Build a private app")
        job_id = job.id

    with caplog.at_level(logging.WARNING, logger="asset.studio.builder"):
        studio_job_service.start_job_thread(job_id)
        finished = _wait_job(job_id)

    assert finished.status == "failed"
    assert finished.error_code == "provider_auth_rejected"
    assert finished.error_message == (
        "The application builder is unavailable right now. Please try again later."
    )

    with SessionLocal() as db:
        events = (
            db.query(StudioJobEvent)
            .filter_by(job_id=job_id)
            .order_by(StudioJobEvent.seq)
            .all()
        )
        parsed = [
            (event.event_type, json.loads(event.payload_json)) for event in events
        ]
        assert (
            db.scalar(
                select(StudioAppVersion).where(
                    StudioAppVersion.project_id == project_id
                )
            )
            is None
        )
        assert db.get(StudioProject, project_id).current_app_version_id is None

    types = [event_type for event_type, _ in parsed]
    assert "preview_ready" not in types
    assert types[-1] == "done"
    build = next(payload for event_type, payload in parsed if event_type == "build")
    assert build["status"] == "failed"
    assert build["error_code"] == "provider_auth_rejected"
    assert build["failure_category"] == "provider_auth_rejected"
    error_event = next(
        payload for event_type, payload in parsed if event_type == "error"
    )
    assert error_event["code"] == "provider_auth_rejected"
    assert secret not in error_event["detail"]

    records = [
        record for record in caplog.records if record.name == "asset.studio.builder"
    ]
    assert records
    recorded = records[-1]
    assert recorded.failure_category == "provider_auth_rejected"
    assert recorded.http_status == 401
    assert recorded.provider_request_id == "req_job"
    assert recorded.error_code == "provider_auth_rejected"
    assert recorded.error_message == "Provider call failed."
    for field in (
        "job_id",
        "phase",
        "transport",
        "model",
        "exception_class",
        "http_status",
        "provider_request_id",
        "failure_category",
        "project_id",
        "error_code",
        "error_message",
    ):
        assert secret not in str(getattr(recorded, field, ""))
    assert "api_key" not in recorded.__dict__
    assert "authorization" not in recorded.__dict__
