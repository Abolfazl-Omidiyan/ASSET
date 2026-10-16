# Performance & scaling

Notes on how ASSET behaves under load and how to scale it. Kept honest: the
"read replica" and multi-instance items are **documented approaches**, not yet
provisioned — this repo runs a single API + Postgres (or SQLite in dev).

## Connection pooling

`DATABASE_POOL_SIZE` (default 5) and `DB_MAX_OVERFLOW` (default 10) size the
SQLAlchemy pool for server databases; they are ignored for SQLite. With a single
API instance this caps concurrent DB work at `pool + overflow` connections per
process. When running multiple API replicas, keep
`(pool_size + max_overflow) * replicas` comfortably below Postgres'
`max_connections` (or put PgBouncer in front).

## Caching

`app/core/cache.py` provides a Redis-optional cache with an in-process fallback.
`REDIS_URL` empty ⇒ a per-process dict (fine for a single instance, *not* shared
across replicas); set it to enable a shared cache.

What is a good candidate for caching:

| Data | TTL | Notes |
| --- | --- | --- |
| `/health/ready` dependency checks | ~5s | avoid hammering the DB on probe storms |
| Published content modules (`GET /content`) | 60–300s | changes only on publish/moderation |
| Admin `/stats` + `/usage` | 30–60s | dashboards tolerate staleness |
| Login rate-limit counters | window-sized | already keyed per email/IP |

Do **not** cache learner-specific writes (`/quiz/*/answer`, chat) — correctness
and the daily cost ceiling depend on fresh reads.

## Read replicas

The session factory in `app/db/session.py` binds a single engine. To add a
read replica later: create a second engine for the replica and route read-only
sessions to it via a bind key or a dedicated dependency; Alembic migrations and
all writes stay on the primary. Only worth doing once read volume dominates.

## Load testing

`scripts/loadtest.py` is a dependency-free smoke benchmark (httpx + asyncio):

```bash
cd apps/api
python scripts/loadtest.py --base-url http://127.0.0.1:8000 \
    --concurrency 25 --requests 500 \
    --email me@example.com --password password123
```

It prints throughput and p50/p95/p99 latencies and exits non-zero on transport
errors or 5xx responses (usable in CI as a crude regression gate). For a
production-like run, point k6/Locust at a staging deployment with Postgres and
Redis enabled and realistic payloads.

## Known cost guardrails

- **Per-user, per-UTC-day LLM ceiling** (`MAX_DAILY_AGENT_CALLS`, default 300) is
  enforced in `app/services/observability.py` and returns 429 when exceeded.
- **Login throttling** (`LOGIN_RATE_LIMIT`, `LOGIN_RATE_WINDOW_S`) protects the
  auth surface; the counters live in the same optional cache.
- The admin **usage** rollup (`/admin/usage`) is the first place to look when
  token spend rises.
