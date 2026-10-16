"""Probe provider knobs that affect time-to-first-token (e.g. disabling hidden
'reasoning' tokens on NVIDIA Nemotron models). Exploratory.

    python scripts/probe_thinking.py
"""

from __future__ import annotations

import time

from app.agents.providers import get_client
from app.core.config import settings

SYSTEM = "You are a friendly English tutor. Reply in 2 sentences, markdown, no JSON."
USER = "Tell me something interesting about learning English."

VARIANTS: list[tuple[str, dict]] = [
    ("baseline", {}),
    ("enable_thinking=False", {"chat_template_kwargs": {"enable_thinking": False}}),
    ("thinking=False", {"chat_template_kwargs": {"thinking": False}}),
    ("reasoning_effort=low", {"reasoning_effort": "low"}),
    (
        "enable_thinking=False+force_nonempty",
        {"chat_template_kwargs": {"enable_thinking": False, "force_nonempty_content": True}},
    ),
]


def try_variant(label: str, extra: dict) -> None:
    client = get_client()
    start = time.perf_counter()
    ttfb = None
    chunks = 0
    text = ""
    try:
        stream = client.chat.completions.create(
            model=settings.ai_model_name,
            messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}],
            temperature=0.7,
            max_tokens=200,
            stream=True,
            **({"extra_body": extra} if extra else {}),
        )
        for chunk in stream:
            try:
                delta = chunk.choices[0].delta
            except Exception:
                continue
            piece = getattr(delta, "content", None) or ""
            if piece:
                if ttfb is None:
                    ttfb = time.perf_counter() - start
                chunks += 1
                text += piece
    except Exception as exc:  # noqa: BLE001
        print(f"{label:<40} ERROR: {str(exc)[:80]}")
        return
    print(
        f"{label:<40} ttfb={('%.2fs' % ttfb) if ttfb else '  n/a':>7}  "
        f"total={time.perf_counter() - start:5.2f}s  chunks={chunks:>3}  {text[:50]!r}"
    )


def main() -> int:
    print(f"model: {settings.ai_model_name}\n")
    for label, extra in VARIANTS:
        try_variant(label, extra)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
