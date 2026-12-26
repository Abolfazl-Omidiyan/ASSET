"""Studio Builder PydanticAI transport — offline tests only.

No provider is contacted: model behaviour is scripted with FunctionModel
and tool registration is inspected with TestModel. The direct OpenAI
transport regression is covered here and by test_studio_builder_real.
"""

from __future__ import annotations

import asyncio

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from app.agents.providers import AgentNotConfigured
from app.agents.pydantic_adapter import build_async_openai_client, build_tool_agent
from app.core.config import settings
from app.services.builder.agent import BuilderAgent, BuilderError
from app.services.builder.mock_executor import MockExecutor
from app.services.builder.types import ERR_BUILDER_UNAVAILABLE


def _minimal_files() -> dict[str, str]:
    return {
        "index.html": "<html><body></body></html>",
        "src/main.tsx": "import App from './App';",
        "src/App.tsx": "export default () => null;",
        "src/keep.txt": "keep-me",
    }


def _call(name, args=None):
    return ModelResponse(parts=[ToolCallPart(name, args or {})])


def _text(text="ok"):
    return ModelResponse(parts=[TextPart(text)])


def _scripted(responses, captured=None):
    state = {"i": 0}

    def handler(messages, info):
        if captured is not None:
            captured.append(info)
        resp = responses[min(state["i"], len(responses) - 1)]
        state["i"] += 1
        return resp

    return FunctionModel(handler)


def _pydantic_agent(responses, *, captured=None, **kwargs):
    return BuilderAgent(
        executor=MockExecutor(),
        transport="pydantic_ai",
        pydantic_model=_scripted(responses, captured=captured),
        **kwargs,
    )


# --- Typed tool schemas ---------------------------------------------------------


def test_typed_tool_schemas_expose_seven_builder_tools():
    agent = BuilderAgent(executor=MockExecutor(), transport="pydantic_ai")
    tools = agent._pydantic_tools()
    assert [t.name for t in tools] == [
        "list_files",
        "read_file",
        "write_file",
        "edit_file",
        "delete_file",
        "run_build",
        "finish",
    ]
    # Registering them on a TestModel agent exposes typed JSON schemas.
    tool_agent = build_tool_agent(
        surface="studio", model=TestModel(), tools=tools
    )
    registered = tool_agent._function_toolset.tools
    assert set(registered) == {t.name for t in tools}
    assert all(t.description for t in tools)
    assert all(registered[name].name == name for name in registered)


def test_model_receives_typed_tool_parameter_schemas():
    captured: list = []
    agent = _pydantic_agent(
        [
            _call("write_file", {"path": "src/App.tsx", "content": "export default () => <p>Q</p>;"}),
            _call("run_build"),
            _call("finish", {"summary": "done"}),
            _text(),
        ],
        captured=captured,
    )
    agent.run(base_files=_minimal_files(), user_text="quiz", job_id="j", project_id=1, owner_id=1)
    info = captured[0]
    defs = {d.name: d for d in info.function_tools}
    assert set(defs) == {
        "list_files", "read_file", "write_file", "edit_file",
        "delete_file", "run_build", "finish",
    }
    write_params = defs["write_file"].parameters_json_schema
    assert set(write_params["required"]) == {"path", "content"}
    assert write_params["properties"]["path"]["type"] == "string"
    edit_params = defs["edit_file"].parameters_json_schema
    assert set(edit_params["required"]) == {"path", "old_text", "new_text"}
    finish_params = defs["finish"].parameters_json_schema
    assert finish_params["required"] == ["summary"]


# --- Execution sequencing ---------------------------------------------------------


def test_pydantic_transport_write_build_finish():
    agent = _pydantic_agent(
        [
            _call("write_file", {"path": "src/App.tsx", "content": "export default () => <p>Quiz</p>;"}),
            _call("run_build"),
            _call("finish", {"summary": "done"}),
            _text(),
        ]
    )
    result = agent.run(
        base_files=_minimal_files(), user_text="Build a quiz app",
        job_id="j", project_id=1, owner_id=1,
    )
    assert "Quiz" in result.files["src/App.tsx"]
    assert result.files["src/keep.txt"] == "keep-me"
    assert result.final_build is not None and result.final_build.ok
    assert result.builds == 1
    assert result.summary == "done"
    assert result.prompt_tokens >= 0 and result.completion_tokens >= 0


def test_pydantic_transport_repair_after_failed_build():
    agent = _pydantic_agent(
        [
            _call("write_file", {"path": "src/App.tsx", "content": "export default () => BROKEN; // BUILD_FAIL"}),
            _call("run_build"),
            _call("edit_file", {"path": "src/App.tsx", "old_text": "BROKEN; // BUILD_FAIL", "new_text": "null;"}),
            _call("run_build"),
            _call("finish", {"summary": "repaired"}),
            _text(),
        ]
    )
    result = agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert result.builds == 2
    assert "BROKEN" not in result.files["src/App.tsx"]
    assert result.final_build is not None and result.final_build.ok


def test_finish_without_successful_build_is_rejected():
    # finish is rejected by _apply_tool; the model then answers with plain
    # text, which the malformed loop bounds -> provider_invalid_response
    # (comparable to the direct transport's malformed handling).
    agent = _pydantic_agent(
        [_call("finish", {"summary": "too soon"}), _text("stopped")]
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "provider_invalid_response"


def test_protected_files_cannot_be_deleted_via_typed_tools():
    agent = _pydantic_agent(
        [
            _call("delete_file", {"path": "index.html"}),
            _call("run_build"),
            _call("finish", {"summary": "ok"}),
            _text(),
        ]
    )
    result = agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert "index.html" in result.files


# --- Limits -----------------------------------------------------------------------


def test_pydantic_transport_step_cap_terminates():
    agent = _pydantic_agent([_call("list_files")], max_steps=2, max_builds=10)
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="loop", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "build_failed"


def test_pydantic_transport_build_cap_terminates():
    agent = _pydantic_agent(
        [_call("run_build"), _call("run_build"), _text("end")],
        max_builds=1, max_steps=10,
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "build_failed"


def test_pydantic_transport_token_budget_terminates():
    agent = _pydantic_agent(
        [_call("run_build"), _call("finish", {"summary": "ok"}), _text()],
        max_total_tokens=1,
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "build_failed"


# --- Keyless fail-closed + async client lifecycle ---------------------------------


def test_keyless_pydantic_transport_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "ai_api_key", "")
    monkeypatch.setattr(settings, "studio_ai_api_key", "")
    with pytest.raises(AgentNotConfigured):
        build_async_openai_client(surface="studio")
    agent = BuilderAgent(executor=MockExecutor(), transport="pydantic_ai")
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == ERR_BUILDER_UNAVAILABLE


def test_async_client_is_closed_after_pydantic_run(monkeypatch):
    monkeypatch.setattr(settings, "ai_api_key", "sk-dummy-test-key")
    monkeypatch.setattr(settings, "studio_ai_api_key", "sk-studio-dummy-test")
    created: dict = {}

    from app.agents import pydantic_adapter

    real_factory = pydantic_adapter.build_async_openai_client
    real_builder = pydantic_adapter.build_tool_agent

    def recording_factory(*, surface):
        client = real_factory(surface=surface)
        created["client"] = client
        created["surface"] = surface
        return client

    def recording_builder(**kwargs):
        created["model"] = kwargs.get("model")
        # Offline: scripted model instead of the real provider model.
        kwargs["model"] = _scripted(
            [
                _call("run_build"),
                _call("finish", {"summary": "ok"}),
                _text(),
            ]
        )
        return real_builder(**kwargs)

    monkeypatch.setattr(pydantic_adapter, "build_async_openai_client", recording_factory)
    monkeypatch.setattr(pydantic_adapter, "build_tool_agent", recording_builder)

    agent = BuilderAgent(executor=MockExecutor(), transport="pydantic_ai")
    result = agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert result.final_build is not None and result.final_build.ok
    assert created["surface"] == "studio"
    # The budget wrapper around the client-built OpenAI model reached the
    # agent builder, and the owned client was closed afterwards.
    assert created["model"] is not None
    assert created["client"].is_closed() is True


def test_async_client_close_on_same_loop_via_adapter():
    async def scenario():
        from app.core.config import settings as s

        old = (s.ai_api_key, s.studio_ai_api_key)
        s.ai_api_key = "sk-dummy-test-key"
        s.studio_ai_api_key = "sk-studio-dummy-test"
        try:
            client = build_async_openai_client(surface="studio")
            assert client.is_closed() is False
            await client.close()
            assert client.is_closed() is True
        finally:
            s.ai_api_key, s.studio_ai_api_key = old

    asyncio.run(scenario())


# --- Transport selection + direct regression ----------------------------------------


def test_transport_defaults_to_openai_and_follows_settings(monkeypatch):
    monkeypatch.setattr(settings, "studio_builder_transport", "openai")
    assert BuilderAgent(executor=MockExecutor()).transport == "openai"
    monkeypatch.setattr(settings, "studio_builder_transport", "pydantic_ai")
    assert BuilderAgent(executor=MockExecutor()).transport == "pydantic_ai"
    monkeypatch.setattr(settings, "studio_builder_transport", "bogus")
    agent = BuilderAgent(executor=MockExecutor())
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == ERR_BUILDER_UNAVAILABLE


def test_direct_openai_transport_regression():
    responses = iter([
        {"content": None, "tool_calls": [{"name": "write_file", "args": {"path": "src/App.tsx", "content": "export default () => <p>Hi</p>;"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
        {"content": None, "tool_calls": [{"name": "run_build", "args": {}}], "usage": {}},
        {"content": None, "tool_calls": [{"name": "finish", "args": {"summary": "ok"}}], "usage": {}},
    ])

    def complete(messages, tools):
        return next(responses)

    agent = BuilderAgent(complete_fn=complete, executor=MockExecutor(), transport="openai")
    result = agent.run(base_files=_minimal_files(), user_text="greeting", job_id="j", project_id=1, owner_id=1)
    assert "Hi" in result.files["src/App.tsx"]
    assert result.final_build is not None and result.final_build.ok
    assert result.builds == 1


# --- P1 regression: concurrency, budgets, lifecycle --------------------------------


def _multi_tool_response():
    return ModelResponse(parts=[
        ToolCallPart("write_file", {"path": "src/a.txt", "content": "A"}),
        ToolCallPart("write_file", {"path": "src/b.txt", "content": "B"}),
        ToolCallPart("run_build", {}),
        ToolCallPart("finish", {"summary": "multi"}),
    ])


def test_multi_tool_single_response_executes_sequentially():
    # Audit probe: without sequential mode these raced (finish before
    # run_build completed) and the run failed. Now deterministic order.
    order: list[str] = []
    agent = _pydantic_agent([_multi_tool_response(), _text()])
    original = agent._apply_tool

    def recording(name, args, files, state):
        order.append(name)
        return original(name, args, files, state)

    agent._apply_tool = recording  # type: ignore[method-assign]
    result = agent.run(
        base_files=_minimal_files(), user_text="x",
        job_id="j", project_id=1, owner_id=1,
    )
    assert order == ["write_file", "write_file", "run_build", "finish"]
    assert result.files["src/a.txt"] == "A"
    assert result.files["src/b.txt"] == "B"
    assert result.builds == 1
    assert result.summary == "multi"
    assert result.final_build is not None and result.final_build.ok


def test_request_count_includes_validation_retries():
    calls = {"n": 0}

    def handler(messages, info):
        calls["n"] += 1
        # Always missing required `content`: validation retry then give up.
        return ModelResponse(parts=[ToolCallPart("write_file", {"path": "src/App.tsx"})])

    agent = BuilderAgent(
        executor=MockExecutor(), transport="pydantic_ai",
        pydantic_model=FunctionModel(handler),
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "provider_invalid_response"
    # 1 initial request + 1 framework validation retry (pinned 2.84.0),
    # both counted by the budget wrapper; the run terminates there.
    assert calls["n"] == 2


def test_token_ceiling_stops_run_before_tools_execute():
    class CountingExecutor(MockExecutor):
        def __init__(self):
            self.build_calls = 0

        def execute(self, request):
            self.build_calls += 1
            return super().execute(request)

    executor = CountingExecutor()
    agent = BuilderAgent(
        executor=executor, transport="pydantic_ai", max_total_tokens=1,
        pydantic_model=_scripted([
            _call("write_file", {"path": "src/App.tsx", "content": "export default () => <p>Q</p>;"}),
            _call("run_build"),
            _call("finish", {"summary": "ok"}),
            _text(),
        ]),
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "build_failed"
    # The over-budget first response was discarded by the wrapper before
    # returning to the framework: no tool executed, no build dispatched.
    assert executor.build_calls == 0


def test_plain_text_responses_are_bounded_as_malformed():
    calls = {"n": 0}

    def handler(messages, info):
        calls["n"] += 1
        return _text("I will think...")

    agent = BuilderAgent(
        executor=MockExecutor(), transport="pydantic_ai",
        pydantic_model=FunctionModel(handler),
    )
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == "provider_invalid_response"
    # Initial request + MAX_MALFORMED (2) reprompts, then bounded failure.
    assert calls["n"] == 3


def test_running_event_loop_fails_closed_without_coroutine_leak():
    import warnings

    agent = BuilderAgent(
        executor=MockExecutor(), transport="pydantic_ai",
        pydantic_model=_scripted([_text()]),
    )

    async def scenario():
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
            except BuilderError as exc:
                assert exc.code == ERR_BUILDER_UNAVAILABLE
            else:  # pragma: no cover
                raise AssertionError("expected BuilderError")
            await asyncio.sleep(0)
            leaked = [str(w.message) for w in caught if "never awaited" in str(w.message)]
            assert leaked == []

    asyncio.run(scenario())


def test_studio_keyless_even_with_companion_key_present(monkeypatch):
    from app.agents.providers import is_configured

    monkeypatch.setattr(settings, "ai_api_key", "")
    monkeypatch.setattr(settings, "studio_ai_api_key", "")
    monkeypatch.setattr(settings, "companion_ai_api_key", "sk-companion-dummy-test")
    assert is_configured("companion") is True
    assert is_configured("studio") is False
    with pytest.raises(AgentNotConfigured):
        build_async_openai_client(surface="studio")
    agent = BuilderAgent(executor=MockExecutor(), transport="pydantic_ai")
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == ERR_BUILDER_UNAVAILABLE


def test_client_closed_when_agent_construction_fails(monkeypatch):
    from app.agents import pydantic_adapter

    monkeypatch.setattr(settings, "ai_api_key", "sk-dummy-test-key")
    monkeypatch.setattr(settings, "studio_ai_api_key", "sk-studio-dummy-test")
    created: dict = {}
    real_factory = pydantic_adapter.build_async_openai_client

    def recording_factory(*, surface):
        client = real_factory(surface=surface)
        created["client"] = client
        return client

    def exploding_builder(**kwargs):
        raise RuntimeError("construction failed")

    monkeypatch.setattr(pydantic_adapter, "build_async_openai_client", recording_factory)
    monkeypatch.setattr(pydantic_adapter, "build_tool_agent", exploding_builder)

    agent = BuilderAgent(executor=MockExecutor(), transport="pydantic_ai")
    with pytest.raises(BuilderError) as excinfo:
        agent.run(base_files=_minimal_files(), user_text="x", job_id="j", project_id=1, owner_id=1)
    assert excinfo.value.code == ERR_BUILDER_UNAVAILABLE
    assert created["client"].is_closed() is True


def test_cancellation_closes_async_client(monkeypatch):
    import contextlib

    from app.agents import pydantic_adapter
    from app.services.builder.agent import _PydanticDeps

    monkeypatch.setattr(settings, "ai_api_key", "sk-dummy-test-key")
    monkeypatch.setattr(settings, "studio_ai_api_key", "sk-studio-dummy-test")
    created: dict = {}
    real_factory = pydantic_adapter.build_async_openai_client

    def recording_factory(*, surface):
        client = real_factory(surface=surface)
        created["client"] = client
        return client

    class HangingAgent:
        def parallel_tool_call_execution_mode(self, mode):
            @contextlib.contextmanager
            def cm():
                yield

            return cm()

        async def run(self, prompt, deps=None):
            await asyncio.sleep(60)

    monkeypatch.setattr(pydantic_adapter, "build_async_openai_client", recording_factory)
    monkeypatch.setattr(
        pydantic_adapter, "build_tool_agent", lambda **kwargs: HangingAgent()
    )

    agent = BuilderAgent(executor=MockExecutor(), transport="pydantic_ai")

    async def scenario():
        deps = _PydanticDeps(
            files=_minimal_files(),
            state={"builds": 0, "last_build_ok": None, "final_build": None, "final_build_hash": None},
        )
        task = asyncio.create_task(
            agent._run_pydantic_async(deps=deps, manifest=[], instruction="", user_text="x")
        )
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Shielded close completes once the loop gets another turn.
        for _ in range(20):
            if created["client"].is_closed():
                break
            await asyncio.sleep(0.05)
        assert created["client"].is_closed() is True

    asyncio.run(scenario())
