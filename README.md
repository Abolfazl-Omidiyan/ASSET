# ASSET — Autonomous English Learning Platform

ASSET turns a teacher's prompt into customized lessons, games and exams, and gives
students a fully adaptive, agent-driven learning loop.

Monorepo containing the **Next.js** web app and the **FastAPI** backend.

## Repository layout

```
ASSET/
├─ apps/
│  ├─ web/          # Next.js 16 (App Router, React 19, Tailwind v4)
│  └─ api/          # FastAPI + SQLAlchemy + Alembic
├─ docs/
│  └─ ARCHITECTURE_AND_IMPROVEMENT_PLAN.md   # audit + roadmap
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

## API surface (v1)

| Area | Endpoints |
|---|---|
| Auth | `POST /api/v1/auth/signup`, `/login`, `/refresh`, `/logout` · `GET /auth/me` |
| Users | `GET`/`PATCH /api/v1/users/me` |
| Chat | `GET /api/v1/chat/sessions`, `GET /chat/sessions/{id}/messages`, `POST /chat/messages` |
| Agents | `POST /api/v1/agents/generate` |
| Content | `POST /api/v1/content/generate`, `GET /content`, `POST /content/{id}/status` |
| Progress | `GET /api/v1/progress/me`, `/attempts`, `/skills` · `POST /progress/attempts` |

All user-scoped endpoints require a `Bearer` access token; identity is derived
server-side from the token (never from the request body/path).

## Status

Phases 0–3 of the roadmap are implemented: monorepo + hygiene, JWT auth &
authorization hardening, backend restructure, and frontend integration.
See `docs/ARCHITECTURE_AND_IMPROVEMENT_PLAN.md` for the full plan and progress log.

## Security notes

- Never commit real `.env` files — `.gitignore` blocks them.
- Rotate `SECRET_KEY` and `AI_API_KEY` if they were ever committed.
