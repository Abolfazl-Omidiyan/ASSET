"""Agent latency probe + model lister.

Usage (from ``apps/api``):

    python scripts/bench_agent.py models              # list provider models
    python scripts/bench_agent.py bench               # time tutor paths
    python scripts/bench_agent.py bench --model X     # override the model

Reads the configured provider (AI_BASE_URL / AI_API_KEY) and never prints the key.
"""

from __future__ import annotations

import argparse
import sys
import time

from app.agents import orchestrator
from app.agents.providers import get_client, is_configured
from app.core.config import settings


def cmd_models() -> int:
    client = get_client()
    models = client.models.list()
    ids = sorted(m.id for m in models.data)
    print(f"{len(ids)} models available at {settings.ai_base_url}:\n")
    for mid in ids:
        print(" -", mid)
    return 0


def _time_call(label: str, fn) -> dict:
    start = time.perf_counter()
    ttfb = None
    chunks = 0
    text = ""
    for piece in fn():
        if ttfb is None:
            ttfb = time.perf_counter() - start
        chunks += 1
        text += piece
    total = time.perf_counter() - start
    print(
        f"{label:<28} ttfb={('%.2fs' % ttfb) if ttfb else '  n/a':>7}  "
        f"total={total:5.2f}s  chunks={chunks:>3}  chars={len(text):>4}"
    )
    return {"ttfb": ttfb, "total": total, "chars": len(text)}


def cmd_bench(model: str | None, only: str) -> int:
    if model:
        settings.ai_model_name = model
        print(f"model override -> {model}")
    print(f"model: {settings.ai_model_name}\n")

    if only in ("both", "stream"):
        _time_call(
            "conversational (stream)",
            lambda: orchestrator.stream_tutor_reply(
                prompt="Hi! I want to talk about my day in English.",
                level="Beginner",
                name="Ali",
                goals="Business English",
                interests="tech",
                memory_context=None,
            ),
        )

    if only in ("both", "game"):
        start = time.perf_counter()
        payload, meta = orchestrator.tutor_turn(
            prompt="Play a word game with me",
            level="Beginner",
            name="Ali",
            goals="Business English",
            interests="tech",
            memory_context=None,
            mode="game",
        )
        total = time.perf_counter() - start
        print(f"\n{'game (word_order)':<28} total={total:5.2f}s  kind={payload.kind!r}  "
              f"items={len(payload.questions)}")
        for q in payload.questions[:1]:
            print(f"    answer : {q.answer!r}")
            print(f"    tokens : {q.options}")
            print(f"    sorted : {sorted(q.options) == sorted(q.answer.split())}")

    if only in ("both", "quiz"):
        start = time.perf_counter()
        payload, meta = orchestrator.tutor_turn(
            prompt="Quiz me on business vocabulary",
            level="Beginner",
            name="Ali",
            goals="Business English",
            interests="tech",
            memory_context=None,
        )
        total = time.perf_counter() - start
        print(
            f"{'quiz (structured, buffered)':<28} ttfb=  n/a  total={total:5.2f}s  "
            f"questions={len(payload.questions)}  out_tokens={meta.get('completion_tokens')}"
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="ASSET agent latency probe")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("models")
    bench = sub.add_parser("bench")
    bench.add_argument("--model", default=None)
    bench.add_argument("--only", choices=["both", "stream", "quiz", "game"], default="both")
    args = parser.parse_args()

    if not is_configured():
        print("No AI_API_KEY configured.", file=sys.stderr)
        return 1
    if args.command == "models":
        return cmd_models()
    return cmd_bench(args.model, args.only)


if __name__ == "__main__":
    raise SystemExit(main())
