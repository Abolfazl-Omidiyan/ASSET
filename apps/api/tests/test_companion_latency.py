"""Phase 6C: repeatable Companion latency benchmark.

Measures the deterministic request path (routing, context construction,
database work, prompt size) with a *simulated* provider. The provider stub
sleeps proportionally to the system-prompt size (prefill assumption, clearly
labelled) plus a fixed first-token delay, so the same stub is used for both
paths and only the path differs.

These numbers are path overhead, not real provider latency: no network or
model is involved. Real-world TTFT must be measured on a deployment.
"""

from __future__ import annotations

import statistics
import time

import pytest
from sqlalchemy import event

from app.agents import llm
from app.api.v1.routers import chat as chat_router_module
from app.db.session import SessionLocal, engine

API = "/api/v1"
pytestmark = pytest.mark.anyio

ITERATIONS = 15
FIXED_FIRST_TOKEN_S = 0.02
PREFILL_S_PER_CHAR = 0.00002  # simulated: ~1 ms per 50 prompt characters


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((pct / 100) * (len(ordered) - 1))))
    return ordered[index]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _measure(client, token: str, text: str, session_id: str) -> dict:
    state: dict = {"prompt_len": 0, "first_chunk": None, "t0": None, "selects": 0}

    def fake_stream(system_prompt, user_prompt, **kwargs):
        state["prompt_len"] = len(system_prompt)
        time.sleep(FIXED_FIRST_TOKEN_S + PREFILL_S_PER_CHAR * len(system_prompt))
        state["first_chunk"] = time.perf_counter() - state["t0"]
        yield "Hello"
        yield " there"

    llm.stream = fake_stream  # type: ignore[assignment]
    counter = {"n": 0}

    def count(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["n"] += 1

    event.listen(engine, "before_cursor_execute", count)
    try:
        state["t0"] = time.perf_counter()
        counter["n"] = 0
        res = await client.post(
            f"{API}/chat/stream",
            headers=_headers(token),
            json={"text": text, "session_id": session_id},
        )
        total = time.perf_counter() - state["t0"]
        state["selects"] = counter["n"]
    finally:
        event.remove(engine, "before_cursor_execute", count)

    assert res.status_code == 200, res.text
    assert "event: done" in res.text
    return {
        "ttft": state["first_chunk"],
        "total": total,
        "prompt_len": state["prompt_len"],
        "selects": state["selects"],
    }


async def test_simple_greeting_is_faster_and_lighter_than_the_full_path(
    client, learner_token, monkeypatch
):
    monkeypatch.setattr(chat_router_module, "is_configured", lambda *args, **kwargs: True)
    original = llm.stream
    try:
        simple = [
            await _measure(client, learner_token, "hi", f"bench-simple-{i}")
            for i in range(ITERATIONS)
        ]
        full = [
            await _measure(
                client,
                learner_token,
                "how do I improve my English speaking?",
                f"bench-full-{i}",
            )
            for i in range(ITERATIONS)
        ]
    finally:
        llm.stream = original  # type: ignore[assignment]

    with SessionLocal() as db:
        from app.models.chat import ChatHistory

        for row in db.query(ChatHistory).filter(ChatHistory.session_id.like("bench-%")):
            db.delete(row)
        db.commit()

    def summary(name: str, rows: list[dict]) -> None:
        ttft = [r["ttft"] for r in rows]
        total = [r["total"] for r in rows]
        print(
            f"BENCH {name}: ttft_p50={statistics.median(ttft) * 1000:.1f}ms "
            f"ttft_p95={_percentile(ttft, 95) * 1000:.1f}ms "
            f"total_p50={statistics.median(total) * 1000:.1f}ms "
            f"total_p95={_percentile(total, 95) * 1000:.1f}ms "
            f"prompt_chars={rows[0]['prompt_len']} selects={rows[0]['selects']}"
        )

    summary("simple 'hi'", simple)
    summary("full chat", full)

    # Deterministic path facts (independent of machine speed):
    assert simple[0]["prompt_len"] < full[0]["prompt_len"]
    assert simple[0]["selects"] < full[0]["selects"]
    # With the same provider stub, the lighter path reaches first token sooner.
    assert statistics.median(r["ttft"] for r in simple) < statistics.median(
        r["ttft"] for r in full
    )
