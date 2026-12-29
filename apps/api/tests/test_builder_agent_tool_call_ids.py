"""Regression tests for direct OpenAI transport tool-call handling.

Covers exact ``tool_call_id`` preservation through the complete message loop,
multiple tool calls, malformed arguments and IDs, legacy fallbacks, and the
structured non-secret failure diagnostics. No real provider is contacted:
``complete_fn`` / ``_chat_completions`` are scripted.
"""

from __future__ import annotations

import copy
import json
import logging
from types import SimpleNamespace

import pytest
from app.agents import providers
from app.services.builder.agent import BuilderAgent
from app.services.builder.mock_executor import MockExecutor
from app.services.builder.types import BuilderError


def _minimal_files() -> dict[str, str]:
    return {
        "index.html": "<html><body></body></html>",
        "src/main.tsx": "import App from './App';",
        "src/App.tsx": "export default () => null;",
    }


def _call(name, args=None, call_id=None, raw_arguments=None):
    call = {"name": name, "args": args if args is not None else {}}
    if call_id is not None:
        call["tool_call_id"] = call_id
    if raw_arguments is not None:
        call["raw_arguments"] = raw_arguments
    return {"content": None, "tool_calls": [call], "usage": {}}


def _scripted(responses, captured=None):
    state = {"i": 0}

    def complete(messages, tools):
        if captured is not None:
            captured.append(copy.deepcopy(messages))
        resp = responses[min(state["i"], len(responses) - 1)]
        state["i"] += 1
        if isinstance(resp, Exception):
            raise resp
        return resp

    return complete


def _run_agent(responses, *, captured=None, **kwargs):
    agent = BuilderAgent(
        complete_fn=_scripted(responses, captured=captured),
        executor=MockExecutor(),
        **kwargs,
    )
    return agent.run(
        base_files=_minimal_files(),
        user_text="x",
        job_id="job-1",
        project_id=1,
        owner_id=1,
    )


def _fake_completion(tool_calls=None, content=None):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tool_calls)
            )
        ],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=4),
    )


def test_default_complete_preserves_ids_and_raw_arguments(monkeypatch):
    seen: dict = {}
    tool_calls = [
        SimpleNamespace(
            id="call_alpha",
            function=SimpleNamespace(name="list_files", arguments="{}"),
        ),
        SimpleNamespace(
            id="call_beta",
            function=SimpleNamespace(
                name="write_file",
                arguments='{"path":"src/App.tsx","content":"x"}',
            ),
        ),
    ]

    def fake_get_client(surface):
        seen["client_surface"] = surface
        return object()

    def fake_chat(client, *, surface, **kwargs):
        seen["chat_surface"] = surface
        seen["model"] = kwargs.get("model")
        seen["tool_choice"] = kwargs.get("tool_choice")
        return _fake_completion(tool_calls=tool_calls)

    monkeypatch.setattr(providers, "get_client", fake_get_client)
    monkeypatch.setattr("app.agents.llm._chat_completions", fake_chat)
    loop = BuilderAgent.__new__(BuilderAgent)
    out = loop._default_complete(
        [{"role": "user", "content": "x"}], [{"name": "list_files"}]
    )

    assert seen["client_surface"] == "studio"
    assert seen["chat_surface"] == "studio"
    assert seen["tool_choice"] == "auto"
    calls = out["tool_calls"]
    assert [c["name"] for c in calls] == ["list_files", "write_file"]
    assert [c["tool_call_id"] for c in calls] == ["call_alpha", "call_beta"]
    assert [c["raw_arguments"] for c in calls] == [
        "{}",
        '{"path":"src/App.tsx","content":"x"}',
    ]
    assert calls[0]["args"] == {}
    assert calls[1]["args"] == {"path": "src/App.tsx", "content": "x"}


def test_default_complete_normalizes_missing_and_malformed_ids_and_arguments(
    monkeypatch,
):
    tool_calls = [
        SimpleNamespace(
            id=None,
            function=SimpleNamespace(name="list_files", arguments="{}"),
        ),
        SimpleNamespace(
            id="",
            function=SimpleNamespace(name="list_files", arguments="{}"),
        ),
        SimpleNamespace(
            id="   ",
            function=SimpleNamespace(name="list_files", arguments="{}"),
        ),
        SimpleNamespace(
            id=123,
            function=SimpleNamespace(name="write_file", arguments="{broken"),
        ),
        SimpleNamespace(
            id="call_ok",
            function=SimpleNamespace(name="finish", arguments='{"summary":"ok"}'),
        ),
    ]

    def fake_chat(client, *, surface, **kwargs):
        return _fake_completion(tool_calls=tool_calls)

    monkeypatch.setattr(providers, "get_client", lambda surface: object())
    monkeypatch.setattr("app.agents.llm._chat_completions", fake_chat)
    loop = BuilderAgent.__new__(BuilderAgent)
    out = loop._default_complete([{"role": "user", "content": "x"}], [])

    calls = out["tool_calls"]
    assert [c["tool_call_id"] for c in calls] == [
        None,
        None,
        None,
        None,
        "call_ok",
    ]
    assert calls[3]["args"] == {"_malformed_arguments": "{broken"}
    assert calls[3]["raw_arguments"] == "{broken"
    assert calls[4]["raw_arguments"] == '{"summary":"ok"}'


def test_default_complete_non_tool_response_behavior(monkeypatch):
    def fake_chat(client, *, surface, **kwargs):
        return _fake_completion(content="plain answer")

    monkeypatch.setattr(providers, "get_client", lambda surface: object())
    monkeypatch.setattr("app.agents.llm._chat_completions", fake_chat)
    loop = BuilderAgent.__new__(BuilderAgent)
    out = loop._default_complete([{"role": "user", "content": "x"}], [])

    assert out["content"] == "plain answer"
    assert out["tool_calls"] == []
    assert out["usage"] == {"prompt_tokens": 3, "completion_tokens": 4}


def test_one_tool_call_message_has_matching_assistant_and_tool_id():
    captured: list = []
    responses = [
        _call("list_files", {}, call_id="call_1", raw_arguments="{}"),
        _call("run_build", {}, call_id="call_2", raw_arguments="{}"),
        _call("finish", {"summary": "ok"}, call_id="call_3", raw_arguments='{"summary":"ok"}'),
    ]
    result = _run_agent(responses, captured=captured)
    assert result.final_build is not None and result.final_build.ok

    second_call_messages = captured[1]
    assistant_msgs = [
        m for m in second_call_messages
        if m.get("role") == "assistant" and m.get("tool_calls")
    ]
    assert len(assistant_msgs) == 1
    assert assistant_msgs[0]["tool_calls"] == [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "list_files", "arguments": "{}"},
        }
    ]
    tool_msgs = [m for m in second_call_messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0]["tool_call_id"] == "call_1"
    assert "name" not in tool_msgs[0]
    assert "files" in json.loads(tool_msgs[0]["content"])


def test_multiple_tool_calls_preserve_ids_order_and_association_through_loop():
    captured: list = []
    responses = [
        {
            "content": None,
            "tool_calls": [
                {
                    "name": "write_file",
                    "args": {"path": "src/App.tsx", "content": "export default () => null;"},
                    "tool_call_id": "call_write",
                    "raw_arguments": '{"path":"src/App.tsx","content":"export default () => null;"}',
                },
                {
                    "name": "list_files",
                    "args": {},
                    "tool_call_id": "call_list",
                    "raw_arguments": "{}",
                },
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        },
        _call("run_build", {}, call_id="call_build", raw_arguments="{}"),
        _call("finish", {"summary": "done"}, call_id="call_finish", raw_arguments='{"summary":"done"}'),
    ]
    result = _run_agent(responses, captured=captured)
    assert result.final_build is not None and result.final_build.ok

    messages = captured[1]
    assistant_msgs = [
        m for m in messages
        if m.get("role") == "assistant" and m.get("tool_calls")
    ]
    assert len(assistant_msgs) == 1
    assert [c["id"] for c in assistant_msgs[0]["tool_calls"]] == [
        "call_write",
        "call_list",
    ]
    assert [c["function"]["name"] for c in assistant_msgs[0]["tool_calls"]] == [
        "write_file",
        "list_files",
    ]
    assert assistant_msgs[0]["tool_calls"][0]["function"]["arguments"] == (
        '{"path":"src/App.tsx","content":"export default () => null;"}'
    )
    tool_msgs = [m for m in messages if m.get("role") == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["call_write", "call_list"]
    assert all("name" not in m for m in tool_msgs)
    assert json.loads(tool_msgs[0]["content"])["path"] == "src/App.tsx"
    assert "src/App.tsx" in json.loads(tool_msgs[1]["content"])["files"]

    # Through the rest of the loop, earlier assistant/tool pairs remain paired
    # and ordered, and every new tool result carries its matching id.
    final_messages = captured[-1]
    assistant_ids = [
        c["id"]
        for m in final_messages
        if m.get("role") == "assistant" and m.get("tool_calls")
        for c in m["tool_calls"]
    ]
    tool_ids = [
        m["tool_call_id"] for m in final_messages if m.get("role") == "tool"
    ]
    assert assistant_ids == ["call_write", "call_list", "call_build"]
    assert tool_ids == ["call_write", "call_list", "call_build"]


def test_missing_and_malformed_ids_are_not_fabricated_or_replaced_by_name():
    captured: list = []
    responses = [
        _call("list_files", {}),
        _call("run_build", {}),
        _call("finish", {"summary": "ok"}),
    ]
    result = _run_agent(responses, captured=captured)
    assert result.final_build is not None and result.final_build.ok

    messages = captured[-1]
    assert not any(
        m.get("role") == "assistant" and m.get("tool_calls") for m in messages
    )
    tool_msgs = [m for m in messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 2
    assert all("tool_call_id" not in m for m in tool_msgs)
    assert [m.get("name") for m in tool_msgs] == ["list_files", "run_build"]

    # A blank/whitespace id is malformed too: it is not passed through and the
    # tool name is never substituted as an id. Mixed valid/id-less calls still
    # preserve the valid id and ordering.
    captured2: list = []
    responses2 = [
        {
            "content": None,
            "tool_calls": [
                {"name": "list_files", "args": {}, "tool_call_id": "call_ok"},
                {"name": "read_file", "args": {"path": "src/App.tsx"}, "tool_call_id": ""},
                {"name": "list_files", "args": {}, "tool_call_id": "   "},
            ],
            "usage": {},
        },
        _call("run_build", {}, call_id="call_build"),
        _call("finish", {"summary": "ok"}, call_id="call_finish"),
    ]
    result2 = _run_agent(responses2, captured=captured2)
    assert result2.final_build is not None and result2.final_build.ok
    messages2 = captured2[1]
    assistant_msgs2 = [
        m for m in messages2
        if m.get("role") == "assistant" and m.get("tool_calls")
    ]
    assert len(assistant_msgs2) == 1
    assert [c.get("id") for c in assistant_msgs2[0]["tool_calls"]] == [
        "call_ok",
        None,
        None,
    ]
    assert all(
        c["function"]["name"] != c.get("id")
        for c in assistant_msgs2[0]["tool_calls"]
        if "id" in c
    )
    tool_msgs2 = [m for m in messages2 if m.get("role") == "tool"]
    assert tool_msgs2[0]["tool_call_id"] == "call_ok"
    assert "tool_call_id" not in tool_msgs2[1]
    assert tool_msgs2[1]["name"] == "read_file"
    assert "tool_call_id" not in tool_msgs2[2]
    assert tool_msgs2[2]["name"] == "list_files"
    assert [t.get("tool_call_id") for t in tool_msgs2] == ["call_ok", None, None]


def test_malformed_tool_arguments_preserve_id_and_continue():
    captured: list = []
    responses = [
        {
            "content": None,
            "tool_calls": [
                {
                    "name": "write_file",
                    "args": {"_malformed_arguments": "{oops"},
                    "raw_arguments": "{oops",
                    "tool_call_id": "call_bad",
                }
            ],
            "usage": {},
        },
        _call("run_build", {}, call_id="call_build"),
        _call("finish", {"summary": "ok"}, call_id="call_finish"),
    ]
    result = _run_agent(responses, captured=captured)
    assert result.final_build is not None and result.final_build.ok

    messages = captured[1]
    assistant_msgs = [
        m for m in messages
        if m.get("role") == "assistant" and m.get("tool_calls")
    ]
    assert assistant_msgs[0]["tool_calls"][0]["id"] == "call_bad"
    assert assistant_msgs[0]["tool_calls"][0]["function"]["arguments"] == "{oops"
    tool_msg = next(m for m in messages if m.get("role") == "tool")
    assert tool_msg["tool_call_id"] == "call_bad"
    assert json.loads(tool_msg["content"]) == {"error": "malformed tool arguments"}


def test_non_tool_response_reprompts_and_is_bounded():
    captured: list = []
    responses = [{"content": "thinking only", "tool_calls": [], "usage": {}}]
    with pytest.raises(BuilderError) as excinfo:
        _run_agent(responses, captured=captured)
    assert excinfo.value.code == "provider_invalid_response"
    assert len(captured) == 3
    assert any(
        m.get("role") == "user" and m.get("content") == "Respond with a tool call."
        for m in captured[1]
    )


def test_json_fallback_legacy_messages_remain_name_based():
    captured: list = []
    responses = [
        RuntimeError("tools not supported by this model"),
        {
            "content": '{"tool":"write_file","args":{"path":"src/App.tsx","content":"export default () => <p>Hi</p>;"}}',
            "tool_calls": [],
            "usage": {},
        },
        {"content": '{"tool":"run_build","args":{}}', "tool_calls": [], "usage": {}},
        {"content": '{"tool":"finish","args":{"summary":"ok"}}', "tool_calls": [], "usage": {}},
    ]
    result = _run_agent(responses, captured=captured)
    assert result.final_build is not None and result.final_build.ok
    messages = captured[-1]
    assert not any(
        m.get("role") == "assistant" and m.get("tool_calls") for m in messages
    )
    tool_msgs = [m for m in messages if m.get("role") == "tool"]
    assert len(tool_msgs) == 2
    assert all("tool_call_id" not in m for m in tool_msgs)
    assert [m["name"] for m in tool_msgs] == ["write_file", "run_build"]


def test_mocked_complete_tool_call_round_trip_through_default_transport(monkeypatch):
    """Full direct-transport round trip: fake OpenAI client -> _default_complete."""
    calls_seen: list[dict] = []
    responses = [
        {
            "content": None,
            "tool_calls": [
                SimpleNamespace(
                    id="call_roundtrip_1",
                    function=SimpleNamespace(name="list_files", arguments="{}"),
                )
            ],
            "usage": SimpleNamespace(prompt_tokens=2, completion_tokens=1),
        },
        {
            "content": None,
            "tool_calls": [
                SimpleNamespace(
                    id="call_roundtrip_2",
                    function=SimpleNamespace(name="run_build", arguments="{}"),
                )
            ],
            "usage": SimpleNamespace(prompt_tokens=2, completion_tokens=1),
        },
        {
            "content": None,
            "tool_calls": [
                SimpleNamespace(
                    id="call_roundtrip_3",
                    function=SimpleNamespace(
                        name="finish", arguments='{"summary":"ok"}'
                    ),
                )
            ],
            "usage": SimpleNamespace(prompt_tokens=2, completion_tokens=1),
        },
    ]
    state = {"i": 0}

    class FakeCompletions:
        def create(self, **kwargs):
            calls_seen.append(copy.deepcopy(kwargs))
            item = responses[min(state["i"], len(responses) - 1)]
            state["i"] += 1
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=item["content"], tool_calls=item["tool_calls"]
                        )
                    )
                ],
                usage=item["usage"],
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    monkeypatch.setattr(providers, "get_client", lambda surface: fake_client)
    agent = BuilderAgent(executor=MockExecutor(), transport="openai")
    result = agent.run(
        base_files=_minimal_files(),
        user_text="Build a quiz",
        job_id="job-roundtrip",
        project_id=1,
        owner_id=1,
    )
    assert result.final_build is not None and result.final_build.ok
    assert len(calls_seen) == 3
    assert calls_seen[0]["tools"]
    assert calls_seen[0]["tool_choice"] == "auto"

    second = calls_seen[1]["messages"]
    assistant = next(
        m for m in second if m.get("role") == "assistant" and m.get("tool_calls")
    )
    assert assistant["tool_calls"][0]["id"] == "call_roundtrip_1"
    assert assistant["tool_calls"][0]["function"] == {
        "name": "list_files",
        "arguments": "{}",
    }
    tool = next(m for m in second if m.get("role") == "tool")
    assert tool["tool_call_id"] == "call_roundtrip_1"
    assert json.loads(tool["content"])["files"]

    third = calls_seen[2]["messages"]
    assistant_ids = [
        c["id"]
        for m in third
        if m.get("role") == "assistant" and m.get("tool_calls")
        for c in m["tool_calls"]
    ]
    tool_ids = [m["tool_call_id"] for m in third if m.get("role") == "tool"]
    assert assistant_ids == ["call_roundtrip_1", "call_roundtrip_2"]
    assert tool_ids == ["call_roundtrip_1", "call_roundtrip_2"]


class _ProviderFailure(Exception):
    def __init__(self, message, *, status_code=None, request_id=None):
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id


def test_provider_failure_logs_structured_safe_diagnostics(caplog, monkeypatch):
    monkeypatch.setattr(
        "app.services.builder.agent._configured_model_id", lambda: "test-model"
    )

    def complete(messages, tools):
        raise _ProviderFailure(
            "missing field 'tool_call_id'", status_code=400, request_id="req_123"
        )

    agent = BuilderAgent(complete_fn=complete, executor=MockExecutor())
    with (
        caplog.at_level(logging.WARNING, logger="asset.studio.builder.agent"),
        pytest.raises(BuilderError) as excinfo,
    ):
        agent.run(
            base_files=_minimal_files(),
            user_text="x",
            job_id="job-diag",
            project_id=1,
            owner_id=1,
        )

    assert isinstance(excinfo.value.__cause__, _ProviderFailure)
    assert excinfo.value.provider_diagnostics == {
        "job_id": "job-diag",
        "phase": "agent",
        "transport": "openai",
        "model": "test-model",
        "exception_class": "_ProviderFailure",
        "http_status": 400,
        "provider_request_id": "req_123",
        "failure_category": "provider_request_rejected",
    }
    records = [
        r for r in caplog.records
        if r.name == "asset.studio.builder.agent"
    ]
    assert len(records) == 2
    for record in records:
        assert record.job_id == "job-diag"
        assert record.phase == "agent"
        assert record.transport == "openai"
        assert record.model == "test-model"
        assert record.exception_class == "_ProviderFailure"
        assert record.http_status == 400
        assert record.provider_request_id == "req_123"
        assert record.failure_category == "provider_request_rejected"
        assert "api_key" not in record.__dict__
        assert "authorization" not in record.__dict__


def test_provider_failure_diagnostics_extracts_wrapped_cause():
    from app.services.builder.agent import provider_failure_diagnostics

    inner = _ProviderFailure("rate limited", status_code=429, request_id="req_chain")
    wrapped = BuilderError("builder_unavailable", "Provider call failed.")
    wrapped.__cause__ = inner
    diag = provider_failure_diagnostics(
        wrapped, job_id="job-chain", transport="openai", model="m1"
    )
    assert diag == {
        "job_id": "job-chain",
        "phase": "agent",
        "transport": "openai",
        "model": "m1",
        "exception_class": "_ProviderFailure",
        "http_status": 429,
        "provider_request_id": "req_chain",
        "failure_category": "provider_rate_limited",
    }
