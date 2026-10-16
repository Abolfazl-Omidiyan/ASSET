"""SSE event-timeline check for the tutor stream (perceived-latency proof).

Prints the wall-clock offset of every SSE event so we can see the instant
``status`` ack and when the first ``delta``/``quiz`` arrives.

    python scripts/bench_stream.py --email me@example.com --password secret \
        --prompt "Quiz me on business vocabulary"
"""

from __future__ import annotations

import argparse
import json
import time

import httpx


def sse_timeline(
    base: str, token: str, prompt: str, extra_headers: dict[str, str] | None = None
) -> None:
    start = time.perf_counter()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "text/event-stream",
    }
    headers.update(extra_headers or {})
    with httpx.Client(timeout=180.0) as client:
        with client.stream(
            "POST",
            f"{base}/api/v1/chat/stream",
            headers=headers,
            json={"session_id": "bench", "text": prompt},
        ) as res:
            event = "message"
            for line in res.iter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    try:
                        payload = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        payload = {}
                    detail = payload.get("text") or payload.get("title") or ""
                    if event == "quiz" and payload.get("kind"):
                        detail = f"{payload['kind']} :: {detail}"
                    print(
                        f"  +{time.perf_counter() - start:6.2f}s  {event:<7} "
                        f"{str(detail)[:60]!r}"
                    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--prompt", default="Quiz me on business vocabulary")
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument(
        "--header",
        action="append",
        default=[],
        metavar="'Key: Value'",
        help="extra request header (repeatable), e.g. --header 'ngrok-skip-browser-warning: true'",
    )
    args = ap.parse_args()

    extra_headers: dict[str, str] = {}
    for raw in args.header:
        key, _, value = raw.partition(":")
        extra_headers[key.strip()] = value.strip()

    with httpx.Client(timeout=60.0) as client:
        r = client.post(
            f"{args.base}/api/v1/auth/login",
            json={"email": args.email, "password": args.password},
            headers=extra_headers,
        )
        r.raise_for_status()
        token = r.json()["tokens"]["access_token"]

    print(f"prompt: {args.prompt!r}  ({args.base})")
    sse_timeline(args.base, token, args.prompt, extra_headers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
