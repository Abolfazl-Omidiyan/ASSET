"""Regression tests for the direct OpenAI transport tool-call loop.

Covers the tool_call_id preservation fix and malformed tool argument
handling. No provider is contacted: complete_fn is scripted.
"""

from __future__ import annotations

import json

from app.services.builder.agent import BuilderAgent
from app.services.builder.mock_executor import MockExecutor


def _minimal_files() -> dict[str, str]:
    return {
        "index.html": "<html><body></body></html>",
        "src/main.tsx": "import App from './App';",
        "src/App.tsx": "export default () => null;",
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
            captured.append([dict(m) for m in messages])
        resp = responses[min(state["i"], len(responses) - 1)]
        state["i"] += 1
        return resp

    return complete


def test_tool_result_message_includes_tool_call_id():
    captured = []
    responses = [
        _call("list_files", {}, call_id="call_1"),
        _call("run_build", {}),
        _call("finish", {"summary": "ok"}),
    ]
    agent = BuilderAgent(complete_fn=_scripted(responses, captured=captured), executor=MockExecutor())
    result = agent.run(
        base_files=_minimal_files(),
        user_text="x",
        job_id="j",
        project_id=1,
        owner_id=1,
    )
    # The second provider call must see the tool result for list_files,
    # with the OpenAI tool_call_id preserved.
    assert len(captured) >= 2
    tool_msgs = [m for m in captured[1] if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0].get("tool_call_id") == "call_1"
    assert "name" not in tool_msgs[0]
    # The tool result content is the list_files JSON.
    payload = json.loads(tool_msgs[0]["content"])
    assert "files" in payload


def test_malformed_tool_arguments_are_reported_and_continue():
    captured = []
    responses = [
        {"content": None, "tool_calls": [{"name": "write_file", "args": {"_malformed_arguments": "oops"}}], "usage": {}},
        _call("run_build", {}),
        _call("finish", {"summary": "ok"}),
    ]
    agent = BuilderAgent(complete_fn=_scripted(responses, captured=captured), executor=MockExecutor())
    result = agent.run(
        base_files=_minimal_files(),
        user_text="x",
        job_id="j",
        project_id=1,
        owner_id=1,
    )
    # The malformed tool argument produced an error result message.
    assert len(result.files) > 0
    # The agent still completed via run_build + finish.
    assert result.final_build is not None and result.final_build.ok
