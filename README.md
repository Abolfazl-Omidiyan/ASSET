# ASSET — Autonomous English Learning Platform

ASSET turns a teacher's prompt into customized lessons, games and exams, and gives
students a fully adaptive, agent-driven learning loop.

Monorepo containing the **Next.js** web app and the **FastAPI** backend.

## Repository layout

```
ASSET/
├─ apps/
│  ├─ web/          # Next.js 16 (App Router, React 19, Tailwind v4)
│  │  └─ Dockerfile                      # standalone production image
│  └─ api/          # FastAPI + SQLAlchemy + Alembic
│     └─ Dockerfile                      # runs migrations, then uvicorn
├─ .github/workflows/ci.yml              # lint · typecheck · build · pytest · docker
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
cd apps/api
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
cd apps/web
npm install
copy .env.example .env.local           # optional; defaults to local API

npm run dev
```

Open <http://localhost:3000>. The frontend proxies `/api/*` to the backend
(see `next.config.ts`), so no CORS setup is needed in the browser.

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
