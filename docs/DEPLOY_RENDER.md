# Deploy ASSET AI free on Render (24/7-ish public URL)

One **Docker web service on Render's free tier** runs the whole platform:
the Next.js web app serves the public HTTPS URL and proxies `/api/*` to the
FastAPI API inside the same container. No credit card required.

```
Browser ──► Next.js standalone server (0.0.0.0:$PORT)  ← Render's public URL
              └─ /api/* rewrite ──► uvicorn FastAPI (127.0.0.1:8000)
                                       └─ Postgres (free Neon/Supabase) or SQLite
```

`Dockerfile` (repo root) builds it; `docker/space/start.sh` runs it. The
backend already ships the Postgres driver (`psycopg[binary]`), so a server
database is just an env var away.

Free-tier facts (verified Oct 2026):
- 512 MB RAM, **750 instance hours / month** — one always-available service
  fits within a month.
- **Sleeps after 15 minutes** without traffic; next visitor waits ~1 minute.
- **Ephemeral disk** — the container's SQLite file is wiped on every
  spin-down/restart. That's why Step 2 (free Postgres) is not optional if the
  platform is used by real people or collects research data.

> Hugging Face note: creating *Docker Spaces* now requires the paid PRO plan
> ($9/mo). Gradio/Static Spaces are free, but don't fit this app's Next.js +
> FastAPI stack. The container above works on Render (primary), Railway
> ($5/mo trial → Hobby) and any Docker host, including an Oracle Cloud
> Always-Free VM for true 24/7.

---

## Step 1 — Put the code on GitHub (one-time)

1. Create an empty repo: <https://github.com/new> (Private works).
2. From `C:\ASSET`:

```powershell
git remote add github https://github.com/<user>/<repo>.git
git push -u github master
```

> **Token gotcha:** the repo includes `.github/workflows/ci.yml`, so a classic
> Personal Access Token must have **both** `repo` and `workflow` scopes
> (token settings → enable `workflow`), or GitHub rejects the push with
> *"refusing to allow a Personal Access Token to create or update workflow"*.
> Fine-grained tokens: give the repo **Contents** and **Workflows**
> read/write permissions.

## Step 2 — Create a free Postgres (one-time, ~3 minutes)

Free tiers with no card and no expiry: **Neon** (<https://neon.tech>) or
**Supabase** (<https://supabase.com>). Create a database and copy its
connection string, e.g.:

```
postgresql+psycopg://user:pass@host/dbname
```

> **Scheme gotcha:** Neon/Supabase hand you a `postgresql://...` URL — the
> backend runs on the `psycopg` (v3) driver, which SQLAlchemy only picks when
> the scheme is `postgresql+psycopg://`. Insert `+psycopg` after
> `postgresql:` before pasting it into any `DATABASE_URL`. The container's
> boot script checks migrations and exits with this exact hint if the scheme
> is wrong.

This is where user data, conversations, agent runs, and research exports live.
Do **not** use Render's own free Postgres — it expires after 30 days.

## Step 3 — Create the Render web service (~5 minutes)

1. <https://dashboard.render.com> → sign in **with GitHub** → allow access to
   the repo.
2. **New → Web Service** → pick the repo:
   - **Runtime**: Docker
   - **Instance**: **Free**
   - **Health Check Path**: `/`
3. **Environment variables** (from your local `apps/api/.env` — same values
   live on the server):

| Type | Key | Value |
| --- | --- | --- |
| Secret-ish env | `SECRET_KEY` | a fresh 32-byte hex string (`python -c "import secrets; print(secrets.token_hex(32))"`) |
| Secret-ish env | `AI_API_KEY` | your LLM provider key |
| Env | `AI_BASE_URL` | same as your local `.env` |
| Env | `AI_MODEL_NAME` | same as your local `.env` |
| Env | `AI_DISABLE_THINKING` | same as your local `.env` |
| Env | `DATABASE_URL` | the Step 2 Postgres URL |
| Env | `ADMIN_EMAILS` | your email — the first signup with it becomes admin |
| Env | `ENVIRONMENT` | `production` |
| Env | `DEBUG` | `false` |
| Env | `COOKIE_SECURE` | `true` (public URL is HTTPS) |

4. Click **Create Web Service**. First build takes ~7–10 minutes (npm ci +
   Next build + pip install + image assembly), then the URL appears:
   `https://<service-name>.onrender.com`.

## Step 4 — First look & content

- Open the URL → **Sign up** with the `ADMIN_EMAILS` email → that account is
  admin on the cloud instance (promote others via the dashboard later).
- This instance starts with an **empty database** — your local `asset.db`
  never leaves your PC (the deploy context excludes it by design).
- Create teacher/class content there as needed.

## Step 5 — The everyday dev loop from your PC

```powershell
# Develop and test locally, exactly like before:
C:\ASSET\Start-ASSET.exe

# Ship a change:
git add -A
git commit -m "your change"
git push github master        # Render auto-rebuilds and re-releases
```

---

## Notes & troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| First visit hangs ~1 minute | Normal: a free service wakes when it has been asleep for 15+ minutes. Optional: ping the URL every 5 minutes with a free uptime monitor (e.g. UptimeRobot) to keep it awake in the 750-hour allowance. |
| Logs show `ERROR: SECRET_KEY is missing` | `ENVIRONMENT=production` without a real `SECRET_KEY` — add the secret, then **Manual Deploy → Deploy latest commit**. |
| AI replies fail with auth errors | `AI_API_KEY` / `AI_BASE_URL` mismatch with the provider. |
| Data vanished after redeploy | `DATABASE_URL` not set (SQLite in-container). Set it and re-run; the Postgres must house the data from that point forward. |
| Logs show migrations failing or `Can't load plugin: sqlalchemy.dialects:postgresql` | `DATABASE_URL` uses plain `postgresql://` — the required scheme is `postgresql+psycopg://`. The boot script exits with this hint and does not start the API on a broken schema (tables otherwise 500 on every endpoint). |
| Schema missing on a fresh server DB | Migrations run on every container boot (`alembic upgrade head`, 6 revisions → 15 tables). They appear in Logs as "Running Alembic migrations". |
| Build OOM in Logs (`heap out of memory`) | Rare on 512 MB — retry once; if persistent, set `NODE_OPTIONS=--max-old-space-size=2560` on the build command in the Dockerfile, or switch to a GitHub Actions image build + Render "Deploy from image registry". |
| Two services wanted (web + API separate) | Keep one container: the free plan budgets **750 total hours per workspace**, and two 24/7 services would need 1440. |
| AI replies fail with `Function … Not found` / 404 | NVIDIA retired the model id in `AI_MODEL_NAME`. Get the current id from `https://integrate.api.nvidia.com/v1/models` with your key and update `AI_MODEL_NAME` in Render's Environment (as of Oct 2026: `nvidia/nemotron-3.5-super-vl-120b-a12b`). |

## The self-improvement cron (GitHub Actions)

The agent's improvement loop runs daily without anyone opening the console:
`.github/workflows/self-improve.yml` wakes the sleeping service, logs in as a
dedicated admin (`asset.cron.bot@gmail.com` — promoted via SQL, never in
`ADMIN_EMAILS`), then:

1. **Reflect** — `POST /api/v1/agents/improvements/reflect` mines production
   signals into proposals and auto-applies the safe ones (policy focus).
2. **Golden evals** — `POST /api/v1/agents/evals/run` starts the full suite as
   a background batch (one real model turn per case) and polls
   `GET /api/v1/agents/evals/run/{batch_id}` until it settles, so the job fits
   inside request-timeout limits and the evidence lands in `eval_runs`.

Schedule: 04:00 UTC daily (= 07:30 Iran time) plus a manual
`workflow_dispatch` button. Credentials live in three **repository secrets**
(set via the GitHub API with pynacl sealed boxes — never in the repo):

| Secret | Value |
| --- | --- |
| `ASSET_URL` | `https://asset-wuss.onrender.com` (no trailing slash) |
| `ASSET_CRON_EMAIL` | `asset.cron.bot@gmail.com` |
| `ASSET_CRON_PASSWORD` | (the cron account's password — ask the owner) |

After any runtime edit (prompt deactivation, code change), test manually:
**Actions ▸ self-improve ▸ Run workflow**. Success criteria: a green job and
new `eval_runs` rows (improvements console → trend visible).

## Schema-drift convention

Models in `app/models/**` are the source of truth, but a model change without
a migration makes the next boot fail against Postgres. Rule:

1. Edit the model (locally against a **server** DB, e.g. `NEON_DATABASE_URL`
   exported, not the dev SQLite).
2. `alembic revision --autogenerate -m "what changed"` from `apps/api` and
   commit the generated file with the model change. Fresh columns on
   `chat_history`/`practice_questions` also go into the SQLite self-heal map
   in `app/main.py` so dev DBs keep booting.
3. Never edit a released migration; add a new revision.
4. Deployed migrations run automatically on container boot — verify in the
   Render logs ("Running Alembic migrations").

## Security & research notes

- Passwords stay bcrypt-hashed; refresh tokens stay httpOnly cookies; admin
  surfaces and audit trails behave as documented in `docs/ADMIN.md`.
- `ADMIN_EMAILS` grants admin to the first signup with that address — keep it
  to your email while the URL is publicly shared.
- Everything participants do on the public instance is research data in the
  released Postgres: apply the publishing-ethics notes in `docs/ADMIN.md`
  (anonymized `?anonymize=true` export available in Admin ▸ Research).
- Voice (microphone) needs Chrome/Edge + HTTPS — the `onrender.com` URL is
  HTTPS already, so users just allow the mic in their browser.
