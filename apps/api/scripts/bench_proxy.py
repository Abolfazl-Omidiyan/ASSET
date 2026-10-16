"""Time-to-first-byte check for the tutor SSE endpoint (direct and via the web proxy).

    python scripts/bench_proxy.py --email me@example.com --password secret
"""

from __future__ import annotations

import argparse
import json
import time

import httpx


def sse_ttfb(base: str, token: str, prompt: str) -> tuple[float, float, str]:
    start = time.perf_counter()
    ttfb = None
    text = ""
    with httpx.Client(timeout=120.0) as client:
        with client.stream(
            "POST",
            f"{base}/api/v1/chat/stream",
            headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"},
            json={"session_id": "bench", "text": prompt},
        ) as res:
            for line in res.iter_lines():
                if not line:
                    continue
                if ttfb is None and line.startswith("data:"):
                    ttfb = time.perf_counter() - start
                if line.startswith("data:"):
                    try:
                        payload = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    text += payload.get("text", "") or ""
    return (ttfb or -1.0), time.perf_counter() - start, text[:80]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--prompt", default="Tell me something interesting about learning English.")
    args = ap.parse_args()

    for base in ("http://127.0.0.1:8000", "http://localhost:3000"):
        with httpx.Client(timeout=120.0) as client:
            r = client.post(
                f"{base}/api/v1/auth/login",
                json={"email": args.email, "password": args.password},
            )
            r.raise_for_status()
            token = r.json()["tokens"]["access_token"]
        ttfb, total, preview = sse_ttfb(base, token, args.prompt)
        print(f"{base:<24} ttfb={ttfb:5.2f}s  total={total:5.2f}s  text={preview!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
