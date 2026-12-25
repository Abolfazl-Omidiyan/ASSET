"""HTTP 429 / Retry-After safety under the dual-credential architecture.

Guarantees under test:
- A 429 never fails over to another model (only 404-missing does) and never
  switches surface/credential — the same client is reused for every retry.
- complete_json retries a 429 a bounded number of times on the SAME surface,
  honoring Retry-After (delta-seconds and HTTP-date forms), capped.
- Exhausted 429s surface as a stable provider_rate_limited code.
- Per-surface working-model memory never leaks across surfaces.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace

import httpx
import pytest

from app.agents import llm

RETIRED = "nvidia/retired"
PRIMARY = "nvidia/nemotron-3.5-super-vl-120b-a12b"


def _http_error(status: int, headers: dict | None = None) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://provider.example/v1/chat/completions")
    response = httpx.Response(status, request=request, headers=headers or {})
    return httpx.HTTPStatusError(f"{status} error", request=request, response=response)


def _completion(content: str = "hello") -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=2),
    )


class _FakeClient:
    """Records models asked; raises the configured error for every call."""

    def __init__(self, exc: Exception | None = None, broken: set[str] | None = None):
        self.exc = exc
        self.broken = broken or set()
        self.asked: list[str] = []
        outer = self

        class _Completions:
            def create(self, **kwargs):
                outer.asked.append(kwargs.get("model"))
                if outer.exc is not None:
                    raise outer.exc
                if kwargs.get("model") in outer.broken:
                    raise _Missing()
                return _completion()

        class _Chat:
            completions = _Completions()

        self.chat = _Chat()


class _Missing(Exception):
    status_code = 404


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(
        llm, "_working_models", {"studio": None, "companion": None}
    )
    yield
    llm._working_models = {"studio": None, "companion": None}


# --- _chat_completions: 429 propagates, no model failover ----------------------


def test_429_does_not_fail_over_to_next_model(monkeypatch):
    client = _FakeClient(_http_error(429, {"Retry-After": "5"}))
    monkeypatch.setattr(llm, "get_client", lambda surface: client)
    with pytest.raises(llm.AgentError) as err:
        llm.complete("sys", "user", surface="studio", model=RETIRED)
    assert client.asked == [RETIRED]  # exactly one attempt, same model
    assert llm.provider_error_code(err.value) == "provider_rate_limited"


def test_429_uses_same_surface_client_for_every_retry(monkeypatch):
    surfaces_seen: list[str] = []
    calls = {"n": 0}

    def fake_complete(system, user, *, surface, **kwargs):
        surfaces_seen.append(surface)
        calls["n"] += 1
        if calls["n"] == 1:
            raise _http_error(429, {"Retry-After": "3"})
        return '{"ok": true}', 1, 1

    sleeps: list[float] = []
    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(llm.time, "sleep", lambda s: sleeps.append(s))
    result = llm.complete_json("s", "u", surface="companion", retries=2)
    assert result.data == {"ok": True}
    assert surfaces_seen == ["companion", "companion"]  # never rotated/borrowed
    assert result.surface == "companion"
    assert sleeps and sleeps[0] >= 3.0


def test_exhausted_429_retries_raise_rate_limited(monkeypatch):
    attempts = {"n": 0}

    def fake_complete(system, user, *, surface, **kwargs):
        attempts["n"] += 1
        raise _http_error(429, {"Retry-After": "2"})

    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    with pytest.raises(llm.AgentError) as err:
        llm.complete_json("s", "u", surface="studio", retries=1)
    assert attempts["n"] == 2  # bounded: 1 initial + 1 retry
    assert llm.provider_error_code(err.value) == "provider_rate_limited"


# --- Retry-After parsing --------------------------------------------------------


def test_retry_after_delta_seconds_and_cap():
    assert llm._retry_after_seconds(_http_error(429, {"Retry-After": "7"})) == 7.0
    assert llm._parse_retry_after("0") == 0.0
    assert llm._parse_retry_after("-5") == 0.0
    assert llm._parse_retry_after("garbage") is None
    assert llm._parse_retry_after("") is None


def test_retry_after_http_date():
    when = datetime.now(timezone.utc) + timedelta(seconds=42)
    err = _http_error(503, {"Retry-After": format_datetime(when, usegmt=True)})
    parsed = llm._retry_after_seconds(err)
    assert parsed is not None and 35.0 <= parsed <= 45.0


def test_retry_after_huge_value_is_capped_in_sleep(monkeypatch):
    sleeps: list[float] = []
    calls = {"n": 0}

    def fake_complete(system, user, *, surface, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _http_error(429, {"Retry-After": "3600"})
        return '{"ok": true}', 1, 1

    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(llm.time, "sleep", lambda s: sleeps.append(s))
    llm.complete_json("s", "u", surface="studio", retries=1)
    assert sleeps == [llm._RETRY_AFTER_CAP_S]


def test_stream_429_surfaces_rate_limited_without_failover(monkeypatch):
    client = _FakeClient(_http_error(429, {"Retry-After": "4"}))
    monkeypatch.setattr(llm, "get_client", lambda surface: client)
    with pytest.raises(llm.AgentError) as err:
        "".join(llm.stream("s", "u", surface="companion", model=RETIRED))
    assert client.asked == [RETIRED]
    assert llm.provider_error_code(err.value) == "provider_rate_limited"


# --- Working-model memory isolation ----------------------------------------------


def test_proven_model_does_not_leak_across_surfaces(monkeypatch):
    llm._working_models = {"studio": PRIMARY, "companion": None}
    client = _FakeClient(broken={RETIRED})
    monkeypatch.setattr(llm, "get_client", lambda surface: client)

    # Companion has no proven model: it must ask its own chain from RETIRED.
    llm.complete("s", "u", surface="companion", model=RETIRED)
    assert client.asked[0] == RETIRED

    # Companion now remembers PRIMARY for itself; Studio still has its own.
    assert llm._working_models["companion"] == PRIMARY
    assert llm._working_models["studio"] == PRIMARY
    client.asked.clear()
    llm.complete("s", "u", surface="companion", model=RETIRED)
    assert client.asked == [PRIMARY]
