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

## Tutor latency

The tutor chat is the most latency-sensitive surface: the learner is staring at
an empty bubble. Measured against NVIDIA NIM (`nemotron-3-super-120b-a12b`),
time-to-first-token (TTFB) dominated everything — the model spent ~5–9s emitting
hidden "reasoning" tokens before any visible content. Levers, in order of impact:

| Change | Effect |
| --- | --- |
| `AI_DISABLE_THINKING=true` (skip reasoning tokens) | TTFB **5.5s → 1.0s**, total 6.3s → 2.4s |
| Instant `status` SSE event before any model call | perceived feedback at **~0.7s** instead of 7–19s |
| Tighter intent routing + `QUIZ_MAX_TOKENS=900` + "explanation < 15 words" | quiz turn **17–19s → 6–9s** |
| Reused `OpenAI` client (`lru_cache` in `agents/providers.py`) | keeps the provider connection warm (no per-turn TLS handshake) |

Notes:

- `AI_DISABLE_THINKING` uses the vLLM/NeMo `chat_template_kwargs.thinking=false`
  convention and is scoped to the **tutor chat** (`tutor_turn` /
  `stream_tutor_reply`). The planner/generator/verifier content pipeline opts out
  and keeps full reasoning, so fast chat doesn't trade away generation quality.
  Leave it `false` for OpenAI-style APIs (they reject unknown body fields); use
  `AI_EXTRA_BODY={"reasoning_effort": "low"}` there instead (`ai_extra_body` is
  applied to *every* call).
- `AI_TUTOR_MODEL_NAME` lets you point only the tutor at a faster/cheaper model
  while content generation keeps the smart one. Default: empty (reuse `AI_MODEL_NAME`).
- Only a handful of the 80+ models listed by a NIM account are actually enabled;
  probe with `python scripts/bench_agent.py models` and time candidates with
  `python scripts/bench_agent.py bench --only stream --model <id>`.

### Measuring

```bash
cd apps/api
PYTHONPATH=. python scripts/bench_agent.py bench          # TTFB + totals per path
PYTHONPATH=. python scripts/bench_stream.py \
    --email me@example.com --password password123 \
    --prompt "Quiz me on business vocabulary"             # SSE event timeline
PYTHONPATH=. python scripts/probe_thinking.py             # provider body knobs
```

### Rejected optimisations

- **Switching to a smaller model** did *not* help: TTFB was ~8.7s on both the
  120B and a 20B model — the cost is provider queueing + reasoning, not size.
- **`reasoning_effort=low`** returned zero content tokens on Nemotron (unsupported).
- A **two-call "stream the intro, then the quiz"** split remains a future option —
  it would show words at ~1s for quiz intents but doubles LLM calls, so it's
  deliberately not enabled.

### SSE through a tunnel or CDN

Exposing the app through a tunnel (ngrok, Cloudflare) or a CDN introduces two
intermediary behaviours that silently break streaming — the tutor appears to hang
with no error:

- **gzip on `text/event-stream`.** Compressing the stream withholds every event
  until the response finishes. `POST /api/v1/chat/stream` therefore sends
  `Cache-Control: no-cache, no-transform` (and `X-Accel-Buffering: no`) so
  intermediaries leave the body uncompressed. **Do not remove these headers** when
  adding another proxy.
- **A tunnel's browser-warning page** (e.g. ngrok's free "You are about to visit…")
  can be returned *in place of* the stream, so the client parses HTML as SSE and
  renders nothing. Visit the URL once and click through to set the bypass cookie.

Verify through the tunnel — expect incremental `status`/`delta` events and no
`content-encoding: gzip`:

```bash
PYTHONPATH=. python scripts/bench_stream.py \
    --email me@example.com --password password123 \
    --base https://<your-tunnel-host> \
    --header "ngrok-skip-browser-warning: true"
```

