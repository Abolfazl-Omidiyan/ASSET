# ASSET — Production Deployment Runbook (controlled user test)

Scope: split-image deployment (Postgres + Redis + API + Web) behind a
loopback-only bind set and an HTTPS reverse proxy, with real LLM generation
and the GitHub Actions builder. The base `docker-compose.yml` alone is a
**local-dev** stack (mock/stub defaults, published ports) — never deploy it
unmodified. This runbook pairs it with `docker-compose.prod.yml`.

## 1. Prerequisites (owner-provided, never committed)
- Host with **Docker Compose v2.24+** (the prod override uses the `!override`
  tag; verify with `docker compose version`); DNS + TLS for the test origin.
- Secrets entered **only** in the host environment file at the **repo root**
  (Compose interpolation reads the first `-f` file's directory — copying
  `apps/api/.env.example` to `apps/api/.env` does **not** feed Compose):
  `SECRET_KEY` (≥32 chars), `POSTGRES_PASSWORD`, AI key(s),
  `GITHUB_BUILDER_TOKEN` (fine-grained, Actions RW on this repo),
  `STUDIO_BUILDER_BUNDLE_SECRET`. Never commit this file.
- A public HTTPS base URL reachable by GitHub runners for signed bundle
  delivery (`STUDIO_BUILDER_PUBLIC_BASE_URL`); loopback/HTTP are rejected.

## 2. Environment configuration (required for real generation)
Create the repo-root host `.env` (never committed) from
`apps/api/.env.example`. It supplies Compose interpolation for **both**
compose files. Set at minimum:
```
ENVIRONMENT=production
SECRET_KEY=<strong random>
COOKIE_SECURE=true
CORS_ORIGINS=https://<test-origin>
POSTGRES_USER=asset
POSTGRES_PASSWORD=<strong random>            # must match DATABASE_URL below
POSTGRES_DB=asset
# DATABASE_URL is COMPOSED by docker-compose.yml from POSTGRES_*; do not set
# it separately in this file (compose interpolation would ignore the host
# value in favour of the composed string — that is intentional).
AI_BASE_URL=<provider base>
AI_API_KEY=<provider key>                    # or STUDIO_AI_API_KEY below
AI_MODEL_NAME=<provider model id>
STUDIO_BUILDER_ENABLED=true
STUDIO_BUILDER_EXECUTOR=github-actions
STUDIO_BUILDER_AGENT=llm
STUDIO_BUILDER_TRANSPORT=openai              # default; pydantic_ai is opt-in
STUDIO_BUILDER_GITHUB_ENABLED=true
GITHUB_BUILDER_TOKEN=<server-side only>
STUDIO_BUILDER_PUBLIC_BASE_URL=https://<test-origin>
STUDIO_BUILDER_BUNDLE_SECRET=<strong random>
STUDIO_BUILDER_ARTIFACT_DIR=/data/artifacts
```
Optional: `STUDIO_AI_API_KEY`/`STUDIO_AI_MODEL_NAME`,
`COMPANION_AI_API_KEY`/`COMPANION_AI_MODEL_NAME` (per-surface; each falls
back only to the legacy pair), `STUDIO_PREVIEW_PARENT_ORIGIN`,
`RETENTION_*`, `REDIS_URL` (compose sets it), `ADMIN_EMAILS`.
AI/GitHub credentials are interpolated into the **api service only**;
db/redis/web receive none of them.

Fail-closed guarantees: production validation refuses boot without a strong
secret, secure cookie, HTTPS CORS, and Postgres scheme; missing GitHub
token/public-URL/bundle-secret makes real dispatch fail closed
(`builder_unavailable`) — the app never silently falls back to mock/stub
once these are set to real values, and never dispatches without them.

## 3. Initial deployment (exact commands)
From a clean checkout of the release merge commit on the host, with the
repo-root `.env` from §2 in place:
```
docker compose version    # must report v2.24 or newer (!override support)
docker compose -f docker-compose.yml -f docker-compose.prod.yml config --services
docker compose -f docker-compose.yml -f docker-compose.prod.yml build
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```
Verify the effective binds before starting users:
`docker compose -f docker-compose.yml -f docker-compose.prod.yml config`
must show **only** `127.0.0.1:5432`, `127.0.0.1:6379`, `127.0.0.1:8000`,
`127.0.0.1:3000` — the override uses `!override` on every `ports`/`volumes`
entry because Compose otherwise *concatenates* multi-value options and the
base file's `0.0.0.0` bindings would survive. The override sets
`restart: unless-stopped`, mounts the persistent `artifacts` volume at
`/data/artifacts`, and passes the builder environment through. Put
Caddy/nginx in front terminating HTTPS and proxying to web `:3000` (web
rewrites `/api/*` to api `:8000` internally).

## 4. Migration verification
- API entrypoint runs `python -m app.deployment.startup` before uvicorn:
  `alembic upgrade head` (single head expected) — or the identity-verified
  staging path when `ENVIRONMENT=staging` with `STAGING_MIGRATIONS_ENABLED=true`.
- Verify: logs show migrations applied; `alembic current` equals head;
  `GET /health` returns ok with `agent_configured: true` only when a key is set.

## 5. Health checks
- `docker compose ps` — all services healthy/running.
- API image `HEALTHCHECK` → `GET http://127.0.0.1:8000/health`.
- Web image `HEALTHCHECK` → `GET http://127.0.0.1:3000/`.
- Smoke in browser: sign up (teacher), create Artifact + App projects,
  confirm a real build dispatches to GitHub Actions and previews render.

## 6. Live builder validation (once, authorized)
1. Submit one App prompt through the UI.
2. Confirm a `builder-build` workflow run: bundle download OK, pinned Chrome
   SHA-256 verified, adversarial checks all true, runtime checks
   (`runtime_load`, `runtime_root_nonempty`, `runtime_no_page_errors`) all true.
3. Confirm version persisted + `preview_ready` + iframe content renders.
4. Negative control: a prompt engineered to throw at runtime must fail
   `smoke_failed` with **no** version and **no** preview.

## 7. Rollback
1. Stop writes (proxy maintenance page or stop `web`).
2. Redeploy the previous image tags (keep them tagged per release).
3. Migrations in this release are additive/none — schema rollback is
   normally unnecessary; if required, restore the pre-release dump (§8),
   point `DATABASE_URL` at it, deploy the matching image.
4. Roll back the workflow ref and images **together** (executor dispatches
   `master`); verify `/health` + login + generation smoke.

## 8. Backup and restore
```
pg_dump "$DATABASE_URL" --format=custom --file=asset-before-release.dump
# plus: tar the artifacts volume; record {release SHA, alembic current, image tags}
```
Restore drill (before inviting users): restore dump into a scratch DB,
`alembic upgrade head`, run read-only smoke queries/counts. Store dumps
encrypted off-host; never treat an unverified dump as a backup.

## 9. Artifact persistence
Built-app bundles live in `STUDIO_BUILDER_ARTIFACT_DIR` (`/data/artifacts`
volume in the prod override) — back it up with the database; losing it loses
preview bytes for existing versions (source files remain in Postgres blobs).

## 10. Retention cleanup
Periodic (host cron/systemd): `python -m app.cli purge` or admin
`POST /api/v1/admin/maintenance/purge` — chat 365d, agent-runs 365d,
terminal job events 90d (batched; active/queued/leased/clarification jobs
are never purged). Verify counts in the audit log after each run.

## 11. Not in scope for the test
Single-container Render/HF `Dockerfile` path (no builder wiring),
`STUDIO_BUILDER_TRANSPORT=pydantic_ai` (opt-in, offline-proven only),
sandbox executor (disabled), password recovery (provision accounts manually).

## 12. Isolated deployment alongside the live pilot (M8-4I)
Deploy the same release **next to** the existing pilot without touching it,
its containers, Caddy, or data:

- **Directory:** a fresh clone at the release commit (e.g. `/srv/asset-test`),
  never inside the pilot tree.
- **Environment file:** a *separate* repo-root `.env` in that directory
  (owner-filled; never copy pilot secrets — different `SECRET_KEY`, DB
  password, and bundle secret are fine and preferred).
- **Command:**
  ```
  docker compose -p asset-test \
    -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.test.yml \
    config --quiet
  docker compose -p asset-test \
    -f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.test.yml \
    up -d --build
  ```
- **Port allocation (loopback-only, non-conflicting):**
  db `127.0.0.1:15432`, redis `127.0.0.1:16379`, api `127.0.0.1:18000`,
  web `127.0.0.1:13000`. The test override uses `!override` on every
  `ports`/`volumes` entry so base/prod bindings are replaced, never appended.
- **Independent volumes:** project `asset-test` namespaces everything
  (`asset-test_pgdata`, `asset-test_artifacts`, `asset-test_default` network);
  pilot volumes are never reused or shared.
- **Validation before use:**
  ```
  docker compose -p asset-test -f docker-compose.yml -f docker-compose.prod.yml \
    -f docker-compose.test.yml config | grep -E 'published:|host_ip:'
  curl -fsS http://127.0.0.1:18000/health
  ```
  Expect only the four loopback binds above. Test via loopback/SSH tunnel;
  Caddy and the pilot URL stay untouched until a separately authorized cutover.
