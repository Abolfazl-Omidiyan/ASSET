---
title: ASSET AI
emoji: 🎓
colorFrom: indigo
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
short_description: "The tutor that learns you back — AI English learning platform."
---

<!-- The YAML block above is the metadata Hugging Face Spaces reads to build this
     repo as a Docker Space (see docs/DEPLOY_HF_SPACES.md). It is harmless here. -->

# ASSET — Autonomous English Learning Platform

ASSET turns a teacher's prompt into customized lessons, games and exams, and gives
students a fully adaptive, agent-driven learning loop.

Monorepo containing the **Next.js** web app and the **FastAPI** backend.

## ⚡ Run everything in one attempt (backend + frontend + ngrok)

**Double-click one of the two launchers in this folder** — no console needed:

| File | What it does |
| --- | --- |
| `Start-ASSET.exe` | API (:8000) + web (:3000) + your permanent ngrok tunnel, each in its own window. Public URL: `https://cardboard-matter-thespian.ngrok-free.dev` |
| `Stop-ASSET.exe` | Frees ports 3000/8000 and stops ngrok |

Prefer a domain override? Run `Start-ASSET.exe OTHER-DOMAIN.ngrok-free.app` from a terminal.

> On startup the launchers pass `-NoAdmin` (no auto-granted admin — safe for
> public links). For trusted local admin bootstrap, set the environment
> variable `ASSET_ADMIN_EMAIL=you@x.com` before launching. If a window ever
> flashes and nothing starts, check `%LOCALAPPDATA%\Temp\asset_launcher_diag.txt`.
> Source: `scripts\launcher\AssetLauncher.cs` (rebuildable with the
> `csc.exe` command shown at the top of that file).

Console equivalent (same result, script directly):

```powershell
powershell -ExecutionPolicy Bypass -File C:\ASSET\scripts\start-asset.ps1 -Domain cardboard-matter-thespian.ngrok-free.dev
```

| Want to change something? | Command |
| --- | --- |
| No public link yet (localhost only) | `powershell -ExecutionPolicy Bypass -File C:\ASSET\scripts\start-asset.ps1 -NoTunnel` |
| Ports still busy from a previous run | add `-Clean` |
| Share publicly **safely** (no auto-granted admin) | add `-AdminEmail ""` (or use the exe) |
| Stop everything (frees 3000/8000, kills ngrok) | double-click `Stop-ASSET.exe` |

Prefer the manual way? The same thing as three commands in one paste:

```powershell
Start-Process powershell -ArgumentList '-NoExit','-Command','cd C:\ASSET\apps\api; python -m uvicorn app.main:app --port 8000'
Start-Process powershell -ArgumentList '-NoExit','-Command','cd C:\ASSET\apps\web; npm run dev'
Start-Process powershell -ArgumentList '-NoExit','-Command','ngrok http --url=https://YOUR-DOMAIN.ngrok-free.app 3000'
```

Then open **<http://localhost:3000>** (or your ngrok URL from any device).
First time on this machine? Run the one-time installs first: backend
`cd apps\api && pip install -r requirements/dev.txt`, frontend
`cd apps\web && npm install`, and the ngrok one-time setup
(`winget install --id Ngrok.Ngrok -e`, authtoken, permanent domain) in
[Sharing publicly](#sharing-publicly-with-a-permanent-url-ngrok).
Full details live in [Everyday startup](#everyday-startup-windows).

## Cloud deployment (free, 24/7-ish)

The whole platform can run on a free **Hugging Face Space** (Docker SDK):
one container serves the Next.js web app on the public URL and the FastAPI
API behind it. Real visitor data collection and 2-day-sleep behavior are
documented in **[docs/DEPLOY_HF_SPACES.md](docs/DEPLOY_HF_SPACES.md)** — it
covers Space creation, the required secrets/variables, the `git push hf`
deploy loop, and how to keep research data safe (export or free Postgres).

## Repository layout

```
ASSET/
├─ apps/
│  ├─ web/          # Next.js 16 (App Router, React 19, Tailwind v4)
│  │  └─ Dockerfile                      # standalone production image
│  └─ api/          # FastAPI + SQLAlchemy + Alembic
│     └─ Dockerfile                      # runs migrations, then uvicorn
├─ .github/workflows/ci.yml              # lint · typecheck · build · pytest · docker
├─ scripts/
│  ├─ start-asset.ps1                    # start API + web (+ ngrok tunnel) in one command
│  └─ stop-asset.ps1                     # free ports 3000/8000 and stop ngrok
├─ docker-compose.yml                    # postgres + redis + api + web
├─ docs/
│  ├─ ARCHITECTURE_AND_IMPROVEMENT_PLAN.md   # audit + roadmap
│  ├─ ACCESSIBILITY_AND_I18N.md              # a11y + i18n notes
│  ├─ ADMIN.md                               # admin role + tooling
│  ├─ DATA_AND_PRIVACY.md                    # export / erasure / retention
│  └─ PERFORMANCE_AND_SCALING.md             # caching, pooling, load testing
├─ .env.example         # variables for `docker compose`
├─ .gitignore
└─ README.md
```

## Prerequisites

- **Node.js 20.9+** (required by Next.js 16)
- **Python 3.12+**

## Quickstart

### 1. Backend (`apps/api`)

```bash
cd C:\ASSET\apps\api                    # full path — apps\api is not reachable from any other folder
python -m venv .venv
.venv\Scripts\activate                 # Windows
pip install -r requirements/dev.txt

copy .env.example .env                 # then fill in values
uvicorn app.main:app --reload --port 8000
```

- Health: <http://127.0.0.1:8000/health>
- API docs (Swagger): <http://127.0.0.1:8000/docs>
- Tests: `pytest`

### 2. Frontend (`apps/web`)

```bash
cd C:\ASSET\apps\web
npm install
copy .env.example .env.local           # optional; defaults to local API

npm run dev
```

Open <http://localhost:3000>. The frontend proxies `/api/*` to the backend
(see `next.config.ts`), so no CORS setup is needed in the browser.

## Everyday startup (Windows)

This is the "I just turned on my PC" routine. Open **three** PowerShell windows and
run one command in each; leave them open while you use the app.

**1) Backend API — port 8000**

```powershell
cd C:\ASSET\apps\api
$env:ADMIN_EMAILS="admin@asset.local"      # optional: auto-grants the admin role
python -m uvicorn app.main:app --port 8000
```

**2) Web app — port 3000**

```powershell
cd C:\ASSET\apps\web
npm run dev
```

**3) Public link (optional)** — see [Sharing publicly](#sharing-publicly-with-a-permanent-url-ngrok)

```powershell
ngrok http --url=https://YOUR-DOMAIN.ngrok-free.dev 3000
```

Then open <http://localhost:3000> — or your public URL to test from another device.

> **Don't use `--reload`** for normal running/sharing. A stale reloader can serve
> missing routes; add it only while you're actively editing backend code.

### Or start everything with one command

```powershell
powershell -ExecutionPolicy Bypass -File C:\ASSET\scripts\start-asset.ps1 -Domain YOUR-DOMAIN.ngrok-free.app
```

Useful flags:

| Flag | Effect |
|---|---|
| `-Clean` | free ports 3000/8000 from a previous run first |
| `-NoTunnel` | skip the public link (localhost only) |
| `-AdminEmail ""` | don't auto-grant admin (recommended when sharing publicly) |

### Stopping

Close the three windows, or:

```powershell
powershell -ExecutionPolicy Bypass -File C:\ASSET\scripts\stop-asset.ps1
```

## Sharing publicly with a permanent URL (ngrok)

Cloudflare's free *quick* tunnels hand out a random `*.trycloudflare.com` address
that **changes on every restart** — not what you want for a link you send a friend.
ngrok's free tier gives you **one permanent domain** instead, so the URL you share
stays the same forever.

### One-time setup

```powershell
# 1. Install ngrok and keep it current (v3.39+ supports --url and *.ngrok-free.dev)
winget install --id Ngrok.Ngrok -e
ngrok update

# 2. Connect your account. The authtoken is the long string on
#    https://dashboard.ngrok.com/get-started/your-authtoken — it starts with "2".
#    (Don't use a *domain id* here: those start with "rd_".)
ngrok config add-authtoken YOUR_TOKEN_HERE
```

3. Claim your free permanent domain: <https://dashboard.ngrok.com/domains> →
   **New Domain**. You'll get something like
   `cardboard-matter-thespian.ngrok-free.dev` — that hostname is the part that never
   changes.
4. No config needed: `next.config.ts` already trusts `*.ngrok-free.app` and
   `*.ngrok-free.dev`. For any *other* hostname, list it in `apps/web/.env.local` as
   `DEV_ALLOWED_ORIGINS=your.host` and restart `npm run dev`.

### Every day

```powershell
ngrok http --url=https://cardboard-matter-thespian.ngrok-free.dev 3000
```

Send your friend: **https://cardboard-matter-thespian.ngrok-free.dev**

> On ngrok older than 3.39, `--url` doesn't exist; use
> `ngrok http --domain=cardboard-matter-thespian.ngrok-free.dev 3000` instead.

Only **port 3000** is exposed on purpose — the web app proxies `/api/*` to the API
on port 8000, so a single tunnel covers everything (including the streaming AI
replies). Free ngrok shows a one-time "You are about to visit…" page; your friend
clicks **Visit Site** once and never sees it again.

### If the chat shows no reply on the public URL

Streaming (SSE) is the fragile part once the app sits behind a tunnel. Two things
break it, and both look identical — the tutor "thinks" forever and never answers:

1. **The tunnel's warning page.** If a *request* (not just the page load) receives
   ngrok's "You are about to visit…" HTML instead of the stream, the chat has
   nothing to render. Load the site and click **Visit Site** once.
2. **gzip on the stream.** If a proxy gzip-compresses `text/event-stream`, every
   event is withheld until the response finishes — so the reply never appears.
   The stream endpoint sends `Cache-Control: no-cache, no-transform` and
   `X-Accel-Buffering: no` to prevent this; **keep those headers** if you put
   another proxy or CDN in front.

Sanity-check through the tunnel — you want JSON (not an HTML warning page) and no
`content-encoding: gzip` on the stream:

```powershell
curl.exe -s -H "ngrok-skip-browser-warning: true" https://cardboard-matter-thespian.ngrok-free.dev/api/v1/chat/_limits
```

### ⚠️ Before you share an open link

The link you chose is open to anyone who has it. Protect yourself:

- **Do not set `ADMIN_EMAILS`** while sharing publicly. Anyone who signs up with
  that email is auto-promoted to admin. Start with
  `scripts\start-asset.ps1 -AdminEmail ""` (or just omit the `ADMIN_EMAILS` line).
- Set a long, random `SECRET_KEY` in `apps/api/.env` — it signs login tokens.
- Lower `MAX_DAILY_AGENT_CALLS` in `apps/api/.env` to cap AI spend per user/day.
- The dev database (`apps/api/asset.db`) holds your test data; delete it if you'd
  rather friends start clean.

### Lock it down later (one flag)

If you change your mind and want *only* your friend to get in, ngrok can gate the
URL with a Google login — no code changes:

```powershell
ngrok http --url=https://cardboard-matter-thespian.ngrok-free.dev --oauth=google `
    --oauth-allow-email=friend@gmail.com 3000
```


## Run the full stack with Docker

Boots Postgres + Redis + API + Web in one command (no local Python/Node needed):

```bash
cp .env.example .env        # set SECRET_KEY, AI_API_KEY, POSTGRES_PASSWORD
docker compose up --build
```

- Web: <http://localhost:3000>
- API docs: <http://localhost:8000/docs>
- The API container applies Alembic migrations on startup; the web image is a
  minimal Next.js `standalone` build.

## Observability & operations

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness — app + config status (exposes no secrets). |
| `GET /health/ready` | Readiness — verifies the database is reachable. |

- **Structured logging** — one line per request with method, path, status,
  duration and a correlation `request_id`. Set `LOG_JSON=true` for JSON logs.
- **Request IDs** — every request gets an `X-Request-ID` (echoed if supplied),
  included in logs and in the response header.
- **Rate limiting** — failed logins are throttled per email + client IP; Redis
  is used when `REDIS_URL` is set, otherwise an in-process fallback is used.

## Continuous integration

`.github/workflows/ci.yml` runs on every push/PR:

- **API** — installs deps, runs `alembic upgrade head` against a real Postgres
  service, then `pytest` (the suite runs on Postgres in CI).
- **Web** — `npm ci`, ESLint, `tsc --noEmit`, and `next build`.
- **Docker** — builds both production images.

## API surface (v1)

| Area | Endpoints |
|---|---|
| Auth | `POST /api/v1/auth/signup`, `/login`, `/refresh`, `/logout` · `GET /auth/me` |
| Users | `GET`/`PATCH /api/v1/users/me` |
| Chat | `GET /api/v1/chat/sessions`, `GET /chat/sessions/{id}/messages`, `POST /chat/messages`, `POST /chat/stream` (SSE) |
| Agents | `POST /api/v1/agents/generate` |
| Content | `POST /api/v1/content/generate`, `GET /content`, `POST /content/{id}/status` |
| Quiz | `GET /api/v1/quiz/{id}`, `POST /quiz/practice/{id}/answer`, `POST /quiz/modules/{id}/answer` |
| Classroom | `POST`/`GET /api/v1/classes`, `POST /classes/join`, `GET /classes/mine`, `GET /classes/{id}`, `GET`/`POST /classes/{id}/assignments`, `GET /classes/{id}/analytics`, `GET /assignments/mine` |
| Progress | `GET /api/v1/progress/me`, `/attempts`, `/skills`, `/memory`, `/agent-runs` · `POST /progress/attempts` |
| System | `GET /health`, `GET /health/ready` |

All user-scoped endpoints require a `Bearer` access token; identity is derived
server-side from the token (never from the request body/path).

## Status

Phases 0–6 of the roadmap are implemented: monorepo + hygiene, JWT auth &
authorization hardening, backend restructure, frontend integration, the agent
platform (planner→generator→verifier, server-side grading, streaming tutor),
the classroom loop with real analytics, and DevOps (Docker Compose, CI,
Postgres, structured logging & health probes).
See `docs/ARCHITECTURE_AND_IMPROVEMENT_PLAN.md` for the full plan and progress log.

## Security notes

- Never commit real `.env` files — `.gitignore` blocks them.
- Rotate `SECRET_KEY` and `AI_API_KEY` if they were ever committed.
- In production, set a strong `SECRET_KEY`, a real `POSTGRES_PASSWORD`, and
  restrict `CORS_ORIGINS` to your actual domain.
