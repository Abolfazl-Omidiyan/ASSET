# Render Staging Deployment Runbook

Status: owner-controlled staging deployment package. No Render resource is created by this document.

## 1. Required Render resources

- One staging Docker web service.
- One staging PostgreSQL database.
- One HTTPS staging hostname supplied by Render.
- AI provider credentials dedicated to staging where possible.

Do not reuse the production database, production `SECRET_KEY`, or production AI credentials.

## 2. Create staging PostgreSQL

Owner dashboard action:

1. Open Render Dashboard.
2. Select **New → Postgres**.
3. Name: `asset-staging-db`.
4. Region: Oregon if matching the existing production region.
5. Choose a non-production plan appropriate for testing.
6. Create the database.
7. Copy its external connection URL for the web service.

Application behavior: the API reads `DATABASE_URL`; it never provisions a database.

## 3. Create the staging web service

Owner dashboard action:

1. Select **New → Web Service**.
2. Choose the ASSET GitHub repository.
3. Branch: `master`.
4. Runtime: **Docker**.
5. Dockerfile path: `Dockerfile` at repository root.
6. Region: Oregon.
7. Health check path: `/`.
8. No persistent disk: PostgreSQL is external.
9. Create the service, then add the environment variables in section 5.

Do not point this service at a production database.

## 4. Exact Docker configuration

Verified from the root `Dockerfile` and `docker/space/start.sh`:

- Build context: repository root.
- Dockerfile: `Dockerfile`.
- Required build arguments: none.
- API_BASE_URL is baked as `http://127.0.0.1:8000` by the Dockerfile.
- Runtime: FastAPI on `127.0.0.1:8000`, Next.js standalone on `0.0.0.0:$PORT`.
- Render supplies `PORT`; the container defaults to `7860` only when absent.
- `HOSTNAME=0.0.0.0`.
- Startup runs `alembic upgrade head` when `DATABASE_URL` is not SQLite.
- API `/health` is checked internally before the web server starts.
- The public Render health path `/` reaches Next.js, not directly the FastAPI readiness endpoint.
- No persistent disk is required.

## 5. Environment-variable checklist

Values are placeholders only.

### Application

| Name | Required | Default | Staging explicit value | Secret | Source |
|---|---|---|---|---|---|
| `ENVIRONMENT` | Optional | `development` | `staging` | No | `app/core/config.py` |
| `DEBUG` | Optional | `False` | `false` | No | `app/core/config.py` |
| `SECRET_KEY` | Yes for meaningful staging | `dev-insecure-change-me` | New 32+ character staging secret | **Yes** | `app/core/config.py` |
| `LOG_JSON` | Optional | `False` | `true` | No | `app/core/config.py` |
| `LOG_LEVEL` | Optional | `INFO` | `INFO` | No | `app/core/config.py` |
| `PORT` | Platform-supplied | `7860` | Render-managed | No | `docker/space/start.sh`, `Dockerfile` |

### Database

| Name | Required | Default | Staging explicit value | Secret | Source |
|---|---|---|---|---|---|
| `DATABASE_URL` | Yes | `sqlite:///./asset.db` | `postgresql+psycopg://...` staging URL | **Yes** | `app/core/config.py`, `app/db/session.py` |
| `DB_POOL_SIZE` | Optional | `5` | `5` or staging-appropriate | No | `app/core/config.py` |
| `DB_MAX_OVERFLOW` | Optional | `10` | `10` | No | `app/core/config.py` |
| `STAGING_MIGRATIONS_ENABLED` | Staging migration guard | disabled | `true` only for an authorized first migration | No | `app/deployment/staging_guard.py` |
| `STAGING_EXPECTED_DATABASE` | When staging migrations run | empty | Exact staging database name | No | `app/deployment/staging_guard.py` |
| `STAGING_EXPECTED_HOST` | When staging migrations run | empty | Staging DB hostname that resolves to the connected server | No | `app/deployment/staging_guard.py` |

Use `postgresql+psycopg://` for PostgreSQL. A plain `postgresql://` URL selects the wrong SQLAlchemy driver.

### Security and access

| Name | Required | Default | Staging explicit value | Secret | Source |
|---|---|---|---|---|---|
| `COOKIE_SECURE` | Yes on HTTPS | `False` | `true` | No | `app/core/config.py`, `auth_service.py` |
| `CORS_ORIGINS` | Yes | localhost origins | Exact HTTPS staging origin | No | `app/core/config.py`, `app/main.py` |
| `ADMIN_EMAILS` | Recommended | empty | Staging-only admin email | No | `app/core/config.py` |
| `REFRESH_COOKIE_NAME` | Optional | `asset_refresh` | Keep default or staging-specific name | No | `app/core/config.py` |
| `ACCESS_TOKEN_TTL_MIN` | Optional | `30` | `30` | No | `app/core/config.py` |
| `REFRESH_TOKEN_TTL_DAYS` | Optional | `14` | `14` | No | `app/core/config.py` |

### AI provider

| Name | Required | Default | Staging explicit value | Secret | Source |
|---|---|---|---|---|---|
| `AI_API_KEY` | Yes for generation/tutor | empty | Staging key | **Yes** | `app/core/config.py` |
| `AI_BASE_URL` | Yes for non-default provider | `https://api.openai.com/v1` | Provider URL | No | `app/core/config.py` |
| `AI_MODEL_NAME` | Yes | `gpt-4o` | Staging model ID | No | `app/core/config.py` |
| `AI_TUTOR_MODEL_NAME` | Optional | empty → `AI_MODEL_NAME` | Only if using a faster tutor model | No | `app/core/config.py` |
| `AI_VISION_MODEL_NAME` | Optional | empty | Only for image turns | No | `app/core/config.py` |
| `AI_VISION_MODEL_FALLBACKS` | Optional | empty | Only if needed | No | `app/core/config.py` |
| `AI_MODEL_FALLBACKS` | Optional | two built-in IDs | Override for staging provider if needed | No | `app/core/config.py` |
| `AI_REQUEST_TIMEOUT_S` | Optional | `60` | `60` | No | `app/core/config.py` |
| `AI_DISABLE_THINKING` | Provider-dependent | `False` | Match provider requirements | No | `app/core/config.py` |
| `AI_EXTRA_BODY` | Optional | empty | Provider-specific JSON only | May contain provider settings | `app/core/config.py` |

### Optional infrastructure and tuning

| Name | Required | Default | Notes | Source |
|---|---|---|---|---|
| `REDIS_URL` | Optional | empty | In-process fallback when empty | `app/core/config.py` |
| `GAME_MEDIA_ALLOWED_HOSTS` | Optional | empty | External game media disabled by default | `app/core/config.py` |
| `LOGIN_RATE_LIMIT` | Optional | `10` | Failed-login budget | `app/core/config.py` |
| `LOGIN_RATE_WINDOW_S` | Optional | `300` | Rate window | `app/core/config.py` |
| `STUDIO_JOB_LEASE_SECONDS` | Optional | `900` | Durable job lease | `app/core/config.py` |
| `STUDIO_JOB_HEARTBEAT_SECONDS` | Optional | `30` | Lease renewal | `app/core/config.py` |
| `STUDIO_JOB_STREAM_TIMEOUT_SECONDS` | Optional | `900` | SSE tail timeout | `app/core/config.py` |
| `MAX_DAILY_AGENT_CALLS` | Optional | `300` | Per-user LLM ceiling | `app/core/config.py` |
| `RETENTION_CHAT_DAYS` | Optional | `365` | Retention policy | `app/core/config.py` |
| `RETENTION_AGENT_RUN_DAYS` | Optional | `365` | Retention policy | `app/core/config.py` |

## 6. Generate staging secrets

Owner dashboard action:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Store the value directly in Render’s secret environment settings. Never add it to the repository or this runbook.

Use a different `SECRET_KEY` from production.

## 7. Database connection instructions

1. Copy the staging PostgreSQL external URL.
2. Replace `postgresql://` with `postgresql+psycopg://`.
3. URL-encode reserved characters in the username/password.
4. Verify the hostname and database name without printing the password:

```powershell
python -c "import os; from urllib.parse import urlsplit; u=urlsplit(os.environ['DATABASE_URL']); print(u.scheme, u.hostname, u.path)"
```

5. Confirm the host/database are staging, not production.

## 8. First deployment procedure

Owner dashboard action:

1. Confirm all environment variables are saved.
2. For the first staging deployment set:
   - `STAGING_MIGRATIONS_ENABLED=true`
   - `STAGING_EXPECTED_DATABASE=<exact staging DB name>`
   - `STAGING_EXPECTED_HOST=<staging DB hostname>`
3. Click **Manual Deploy → Deploy latest commit**.
4. Watch build and runtime logs.
5. Confirm the guard reports `Staging migration safety verified.`
6. Wait for the Next.js public server and internal API health check.
7. Open the staging HTTPS URL.

Application behavior: for staging, startup validates configuration, requires explicit migration authorization, opens PostgreSQL, checks the connected database name and server address against the expected identity, and only then runs Alembic.

Keep `STAGING_MIGRATIONS_ENABLED=true` for normal staging restarts: startup always performs the verified same-connection migration path when staging. Setting it to `false` intentionally blocks staging startup before migrations. There is no current “skip migrations but start” mode; adding one would require a separate approved change.

## 9. Migration verification

Check logs for:

```text
Running Alembic migrations against DATABASE_URL ...
Migrations applied.
ASSET API healthy.
```

Then verify from staging logs or an authorized shell:

```text
alembic heads
alembic current
```

Expected single head: `m9d0e1f2a3b4`.

Do not run staging migrations against production.

### Startup guard errors

| Message | Meaning | Recovery |
|---|---|---|
| `Staging migrations are disabled` | `STAGING_MIGRATIONS_ENABLED` is missing/false | Set it to `true` only after confirming staging DB identity |
| `must be either true or false` | Invalid authorization value | Use exactly `true` or `false` |
| `STAGING_EXPECTED_DATABASE and STAGING_EXPECTED_HOST are required` | Identity configuration incomplete | Set both from the staging dashboard |
| `Staging database identity mismatch` | Connected database name differs | Stop; correct `DATABASE_URL`; never proceed |
| `Staging database host identity mismatch` | DNS does not resolve to connected server | Stop; check host/proxy configuration |
| `connection failed or timed out` | PostgreSQL unreachable | Check staging DB status and network; do not bypass |
| `Invalid application configuration` | Secret, cookie, CORS, debug or DB URL invalid | Correct the named staging setting |

If startup aborts, Render will not start the web service. Correct the staging environment and redeploy. Never “fix” the guard by pointing it at production.

### Identity verification scope

- The guard compares the **connected server address** with DNS addresses resolved from `STAGING_EXPECTED_HOST`; it does not merely compare URL strings.
- IPv4 and IPv6 values are normalized with `ipaddress`.
- `STAGING_EXPECTED_DATABASE` must exactly equal PostgreSQL `current_database()`.
- Production and development do not require any staging identity variables.
- The previous connection-level TOCTOU gap is closed: Alembic runs through the exact SQLAlchemy connection whose server identity was verified, and the connection stays open until migration execution finishes.
- Remaining network risk is limited to DNS/proxy topology at the moment the verified connection is established. Expected-host DNS must be trusted, and proxies that hide the server address fail closed.
- Managed proxies/private networking that do not expose the expected server address will fail closed.

## 10. Health checks

- Public `/` should render the web application.
- Internal `/health` should report status `ok`.
- Internal `/health/ready` should report database `up`.
- Render’s health check is `/`; a public proxied readiness route does not currently exist.

## 11. Authentication checks

- Sign up with the staging-only `ADMIN_EMAILS` account.
- Log in and refresh the browser.
- Confirm the refresh cookie is set over HTTPS and is httpOnly.
- Open AI Studio (`/ai-studio`; the legacy `/teacher-studio` route redirects here).
- Confirm a second non-admin user cannot access admin surfaces.

## 12. AI provider connectivity checks

- Create a Studio project.
- Submit a small generation request.
- Confirm the job reaches a terminal state.
- Confirm an artifact and version are persisted.
- Confirm the preview renders.
- Submit one revision and confirm a new version.
- Check logs for provider authentication or model-not-found errors without copying secrets.

## 13. Rollback procedure

1. Stop promotion and keep the previous staging image.
2. Redeploy the previous Render image/commit.
3. If a migration is incompatible, restore the verified staging database backup before redeploying the previous image.
4. Do not run a downgrade unless it was rehearsed.
5. Record the failed commit, logs and rollback result.

## 14. Backup and restore considerations

- Enable provider snapshots or point-in-time recovery where available.
- Before a significant staging migration:

```sh
pg_dump "$DATABASE_URL" --format=custom --file=asset-staging-before.dump
```

- Restore into a scratch database and run `alembic upgrade head` before trusting the dump.
- Backups are outside the application container.
- Writes after the backup are lost unless point-in-time recovery exists.

## 15. Production isolation checklist

Before deploying staging, confirm:

- [ ] `DATABASE_URL` host and database name are staging-only.
- [ ] Production `DATABASE_URL` is not copied into staging.
- [ ] `SECRET_KEY` differs from production.
- [ ] `CORS_ORIGINS` contains the staging HTTPS origin only.
- [ ] `COOKIE_SECURE=true`.
- [ ] `DEBUG=false`.
- [ ] AI credentials are staging-appropriate.
- [ ] No production Render service or database is modified.
- [ ] The staging service tracks the intended branch.
- [ ] A backup/rollback path exists.

## Configuration safety findings

1. `ENVIRONMENT=staging` now uses the same fail-closed validation as production for PostgreSQL, `SECRET_KEY`, `COOKIE_SECURE`, HTTPS CORS and `DEBUG=false`.
2. Staging migration startup now requires `STAGING_MIGRATIONS_ENABLED=true`, an exact expected database name and a resolvable expected host. The connected server address must match the resolved host.
3. Host verification depends on DNS resolving to the address PostgreSQL reports through `inet_server_addr()`. Managed proxies or NAT environments that do not expose the expected address will fail closed; owner must verify the actual staging topology.
4. Render health checks reach `/` through Next.js, not directly FastAPI readiness.
5. The public FastAPI `/docs` and `/openapi.json` endpoints are enabled by default.
6. The container entrypoint has no explicit signal-forwarding trap for the background uvicorn process, so graceful API shutdown depends on platform process behavior.

Items 4 and 6 remain separate follow-up risks and are not addressed by this phase.

## Owner dashboard actions versus application behavior

Owner actions:
- Create Render service and database.
- Set secrets and environment variables.
- Choose branch, region, health path and deploy button.

Application behavior:
- Reads environment variables.
- Runs Alembic at startup for a server database.
- Starts API and web processes.
- Enforces API authorization, learner projections, jobs and versions.

## Readiness decision

**STAGING DEPLOYMENT READY WITH OWNER CONTROLS** is the practical state: configuration validation is fail-closed for staging, and migrations require explicit authorization plus verified database identity. The owner still must create isolated Render resources, supply staging-only values and verify the database topology.

No Render change, deployment, external database connection or production migration was performed.
