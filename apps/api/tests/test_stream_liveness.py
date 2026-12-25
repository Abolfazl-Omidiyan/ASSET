"""SSE liveness guards (figure 10: "It keeps thinking; no response").

Two failure shapes on the old build:
- the provider stalls before its first token, idling the response until a
  proxy silently closes it and the client spins forever — fixed by
  heartbeats (STREAM_PING) plus our own silence deadline;
- buffered turns (quiz/lesson plan) sat silent behind one status event —
  fixed by ``_ping_keepalive`` in the route.

Test doubles fake ``_chat_completions`` so no provider is contacted.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from app.agents import llm
from app.agents.providers import AgentError


def _chunk(text: str) -> Any:
    class _Delta:
        def __init__(self, content: str) -> None:
            self.content = content

    class _Choice:
        def __init__(self, content: str) -> None:
            self.delta = _Delta(content)

    class _Chunk:
        def __init__(self, content: str) -> None:
            self.choices = [_Choice(content)]

    return _Chunk(text)


def _install_stream(monkeypatch: Any, chunks: list[Any]) -> None:
    """Fake ``chat.completions.create(stream=True)`` returning a sync iterator."""

    def fake_chat_completions(client: Any, **kwargs: Any) -> Any:
        return iter(chunks)

    monkeypatch.setattr(llm, "get_client", lambda surface: object())
    monkeypatch.setattr(llm, "_chat_completions", fake_chat_completions)


def _drive_sync(gen: Any, limit: int = 200) -> tuple[list[Any], BaseException | None]:
    """Drive a sync generator from async context (llm.stream is a sync gen that
    awaits nothing but blocks on a queue — safe behind an executor thread)."""
    out: list[Any] = []
    error: BaseException | None = None

    async def run() -> None:
        nonlocal error
        try:
            for _ in range(limit):
                item = await asyncio.to_thread(next, gen, StopIteration)
                if item is StopIteration:
                    return
                out.append(item)
        except BaseException as exc:  # noqa: BLE001 - the point of the test
            error = exc

    asyncio.run(run())
    return out, error


def test_stream_yields_content_then_pings_then_clean_timeout(monkeypatch: Any) -> None:
    """Silent provider: pings flow while it thinks, then a clean AgentError."""
    monkeypatch.setattr(llm.settings, "ai_stream_heartbeat_s", 0.1)
    monkeypatch.setattr(llm.settings, "ai_stream_silence_s", 0.4)

    monkeypatch.setattr(llm, "get_client", lambda surface: object())

    class _NeverEnding:
        """One content chunk, then silence forever (simulates a dying queue)."""

        def __init__(self) -> None:
            self._sent = False

        def __iter__(self):
            return self

        def __next__(self):
            if not self._sent:
                self._sent = True
                return _chunk("Hi")
            # Provider goes silent well past the silence deadline: no more
            # chunks at all (as if the upstream queue froze).
            time.sleep(1.0)
            raise RuntimeError("read timeout during stall")

    def fake_chat_completions(client: Any, **kwargs: Any) -> Any:
        return _NeverEnding()

    monkeypatch.setattr(llm, "_chat_completions", fake_chat_completions)
    gen = llm.stream("sys", "hello", surface="companion")
    items, error = _drive_sync(gen, limit=400)

    assert items and items[0] == "Hi"
    assert llm.STREAM_PING in items, "heartbeats must be emitted during provider silence"
    assert isinstance(error, AgentError)
    assert "took too long" in str(error)


def test_stream_happy_path_has_no_pings_and_no_sentinel_leak(monkeypatch: Any) -> None:
    _install_stream(monkeypatch, [_chunk("Hel"), _chunk("lo!")])
    gen = llm.stream("sys", "hello", surface="companion")
    items, error = _drive_sync(gen)
    assert error is None
    assert items == ["Hel", "lo!"]
    assert llm.STREAM_PING not in items


def test_stream_provider_error_surfaces_as_agent_error(monkeypatch: Any) -> None:
    def fake_chat_completions(client: Any, **kwargs: Any) -> Any:
        raise RuntimeError("429 too many requests")

    monkeypatch.setattr(llm, "get_client", lambda surface: object())
    monkeypatch.setattr(llm, "_chat_completions", fake_chat_completions)
    gen = llm.stream("sys", "hello", surface="companion")
    items, error = _drive_sync(gen)
    assert items == []
    assert isinstance(error, AgentError)
    assert "429" in str(error)


def test_ping_keepalive_fast_work_single_result() -> None:
    from app.api.v1.routers.chat import _ping_keepalive

    items = list(_ping_keepalive(lambda: (1, 2), heartbeat_s=10, dead_s=30))
    assert items == [(1, 2)]


def test_ping_keepalive_emits_pings_and_deadline_error() -> None:
    from app.api.v1.routers.chat import _ping_keepalive

    items, error = None, None
    work = lambda: time.sleep(1.0) or (1, 2)  # noqa: E731

    collected: list[Any] = []
    try:
        for item in _ping_keepalive(work, heartbeat_s=0.05, dead_s=0.25):
            collected.append(item)
    except AgentError as exc:
        error = exc
    assert len(collected) >= 2, "expected pings before the deadline"
    assert all(item is None for item in collected)
    assert isinstance(error, AgentError)
    assert "took too long" in str(error)


def test_ping_keepalive_relays_work_errors() -> None:
    from app.api.v1.routers.chat import _ping_keepalive

    def work() -> Any:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        list(_ping_keepalive(work, heartbeat_s=10, dead_s=30))
