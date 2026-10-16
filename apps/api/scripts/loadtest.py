"""Dependency-free load test for the ASSET API.

Runs N concurrent workers issuing mixed requests for a fixed number of
iterations, then reports throughput and latency percentiles. Uses ``httpx`` +
``asyncio`` (both already dev dependencies), so there is nothing to install.

Usage (with the API running on :8000):

    python scripts/loadtest.py --base-url http://127.0.0.1:8000 \\
        --concurrency 25 --requests 500

Add authenticated traffic with a real account:

    python scripts/loadtest.py --email me@example.com --password password123

This is a smoke benchmark, not a substitute for a proper load-testing tool
(k6 / Locust) against a production-like environment.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
from dataclasses import dataclass, field

import httpx


@dataclass
class Stats:
    latencies_ms: list[float] = field(default_factory=list)
    statuses: dict[int, int] = field(default_factory=dict)
    errors: int = 0

    def record(self, status: int | None, elapsed_ms: float) -> None:
        self.latencies_ms.append(elapsed_ms)
        if status is None:
            self.errors += 1
        else:
            self.statuses[status] = self.statuses.get(status, 0) + 1


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((pct / 100) * (len(ordered) - 1))))
    return ordered[index]


async def _login(client: httpx.AsyncClient, base: str, email: str, password: str) -> str | None:
    try:
        res = await client.post(
            f"{base}/api/v1/auth/login", json={"email": email, "password": password}
        )
        if res.status_code == 200:
            return res.json()["tokens"]["access_token"]
    except httpx.HTTPError as exc:
        print(f"login failed: {exc}", file=sys.stderr)
    return None


async def worker(
    client: httpx.AsyncClient,
    base: str,
    stats: Stats,
    sem: asyncio.Semaphore,
    token: str | None,
    iterations: int,
) -> None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    for _ in range(iterations):
        async with sem:
            # Health probe on every iteration; authenticated read when possible.
            path = "/health"
            if token and _ % 2 == 1:
                path = "/api/v1/users/me"
            start = time.perf_counter()
            try:
                res = await client.get(f"{base}{path}", headers=headers)
                status = res.status_code
            except httpx.HTTPError:
                status = None
            stats.record(status, (time.perf_counter() - start) * 1000)


async def run(args: argparse.Namespace) -> int:
    limits = httpx.Limits(max_connections=args.concurrency * 2)
    stats = Stats()
    sem = asyncio.Semaphore(args.concurrency)

    async with httpx.AsyncClient(timeout=args.timeout, limits=limits) as client:
        token = None
        if args.email and args.password:
            token = await _login(client, args.base_url, args.email, args.password)
            if token is None:
                print("Could not authenticate; running unauthenticated.", file=sys.stderr)

        per_worker = max(1, args.requests // args.concurrency)
        started = time.perf_counter()
        await asyncio.gather(
            *[
                worker(client, args.base_url, stats, sem, token, per_worker)
                for _ in range(args.concurrency)
            ]
        )
        duration = time.perf_counter() - started

    total = len(stats.latencies_ms)
    if total == 0:
        print("No requests completed.")
        return 1

    print("\n=== ASSET load test ===")
    print(f"requests      : {total} ({stats.errors} transport errors)")
    print(f"concurrency   : {args.concurrency}")
    print(f"duration      : {duration:.2f}s")
    print(f"throughput    : {total / duration:,.0f} req/s")
    print(f"latency p50   : {_percentile(stats.latencies_ms, 50):.1f} ms")
    print(f"latency p95   : {_percentile(stats.latencies_ms, 95):.1f} ms")
    print(f"latency p99   : {_percentile(stats.latencies_ms, 99):.1f} ms")
    print(f"latency mean  : {statistics.fmean(stats.latencies_ms):.1f} ms")
    print(f"status codes  : {dict(sorted(stats.statuses.items()))}")

    # Non-2xx responses (other than expected 401 without auth) indicate trouble.
    bad = sum(count for code, count in stats.statuses.items() if code >= 500)
    return 0 if bad == 0 and stats.errors == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="ASSET API load test")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--requests", type=int, default=400, help="total requests")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--email", default=None)
    parser.add_argument("--password", default=None)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
