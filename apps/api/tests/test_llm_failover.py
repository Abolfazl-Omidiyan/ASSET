"""Model failover: a provider that retires a model id must not take the tutor down.

Regression for the October 2026 outage — NVIDIA 404'd "Function … Not found for
account" for the configured id and every tutor turn failed until the env var
changed. The chain now walks ``settings.ai_model_fallbacks`` and remembers the
winner for the process.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.agents import llm

RETIRED = "nvidia/retired"
PRIMARY = "nvidia/nemotron-3.5-super-vl-120b-a12b"  # first configured fallback


class _Missing(Exception):
    """Mimics openai.NotFoundError for a retired model function."""

    status_code = 404

    def __str__(self) -> str:
        return "Error code: 404 - Function 'f': Not found for account"


def _completion(content: str = "hello") -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, reasoning_content=None))],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2),
    )


def _stream_chunks() -> list[SimpleNamespace]:
    return [
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="he"))]),
        SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="llo"))]),
    ]


class _Completions:
    def __init__(self, outer: "FakeClient") -> None:
        self._outer = outer

    def create(self, **kwargs):  # noqa: ANN201
        model = kwargs.get("model")
        self._outer.asked.append(model)
        if model in self._outer.broken:
            raise _Missing()
        return _stream_chunks() if kwargs.get("stream") else _completion()


class _Chat:
    def __init__(self, outer: "FakeClient") -> None:
        self.completions = _Completions(outer)


class FakeClient:
    def __init__(self, broken: set[str]) -> None:
        self.broken = broken
        self.asked: list[str] = []
        self.chat = _Chat(self)


class _OtherError(Exception):
    """Anything the provider raises that is NOT a missing model."""


@pytest.fixture(autouse=True)
def _fresh_process(monkeypatch):
    monkeypatch.setattr(llm, "_working_models", {"studio": None, "companion": None})
    yield
    llm._working_models = {"studio": None, "companion": None}


def test_fails_over_when_the_model_is_retired(monkeypatch):
    client = FakeClient({RETIRED})
    monkeypatch.setattr(llm, "get_client", lambda surface: client)

    content, prompt_tokens, completion_tokens = llm.complete(
        "sys", "user", surface="companion", model=RETIRED
    )

    assert content == "hello"
    assert (prompt_tokens, completion_tokens) == (3, 2)
    assert client.asked == [RETIRED, PRIMARY]


def test_working_model_is_remembered_for_the_process(monkeypatch):
    client = FakeClient({RETIRED})
    monkeypatch.setattr(llm, "get_client", lambda surface: client)

    llm.complete("sys", "user", surface="companion", model=RETIRED)
    client.asked.clear()
    llm.complete("sys", "user", surface="companion", model=RETIRED)

    # The retired id is never asked again — the proven model answers directly.
    assert client.asked == [PRIMARY]


def test_stream_fails_over_too(monkeypatch):
    client = FakeClient({RETIRED})
    monkeypatch.setattr(llm, "get_client", lambda surface: client)

    streamed = "".join(llm.stream("sys", "user", surface="companion", model=RETIRED, max_tokens=50))

    assert streamed == "hello"
    assert client.asked == [RETIRED, PRIMARY]


def test_non_404_errors_are_not_masked(monkeypatch):
    client = FakeClient(set())

    def auth_failure(**kwargs):
        client.asked.append(kwargs.get("model"))
        raise _OtherError("401 Unauthorized: invalid api key")

    monkeypatch.setattr(client.chat.completions, "create", auth_failure)
    monkeypatch.setattr(llm, "get_client", lambda surface: client)

    with pytest.raises(llm.AgentError) as error:
        llm.complete("sys", "user", surface="studio", model="whatever")

    # An auth problem must not silently swap models (or hammer the chain).
    assert client.asked == ["whatever"]
    assert "401" in str(error.value)


def test_every_candidate_gone_reports_the_provider_error(monkeypatch):
    client = FakeClient({RETIRED, PRIMARY, "nvidia/nemotron-3.5-lightning-30b-a3b"})
    monkeypatch.setattr(llm, "get_client", lambda surface: client)

    with pytest.raises(llm.AgentError) as error:
        llm.complete("sys", "user", surface="companion", model=RETIRED)

    assert len(client.asked) == len(llm._model_candidates(RETIRED))
    assert "LLM provider error" in str(error.value)
