# ASSET — Repository Inventory (Stage 1 Discovery)

Snapshot: `master` @ `10da967` (2026-12-07), working tree clean at time of scan.
Scope: read-only inspection of configuration, manifests, entry points, migrations,
tests, docs, CI and deployment files. No secrets are reproduced here.

---

## 1. Technology stack (exact versions from manifests)

### Frontend — `apps/web`

| Package | Declared version |
|---|---|
| next | **16.4.0** |
| react / react-dom | **19.3.0** |
| framer-motion | ^14.2.0 |
| lucide-react | ^1.57.0 |
| react-markdown | ^10.1.0 |
| tailwindcss | ^4 |
| @tailwindcss/postcss | ^4.3.3 |
| @tailwindcss/turbopack | ^4 |
| typescript | ^5 |
| eslint | ^9 |
| eslint-config-next | 16.4.0 |
| postcss | ^8.5.30 |
| @types/node / react / react-dom | ^20 / ^19 / ^19 |

- Package manager: **npm** (`package-lock.json` committed).
- TypeScript: `strict: true`, `moduleResolution: "bundler"`, path alias `@/*`.
- Styling: Tailwind CSS v4 via PostCSS; no `tailwind.config.*` file (v4 CSS-first).
- No frontend test runner is declared (no jest/vitest/playwright; no `test` script).

### Backend — `apps/api`

| Package | Declared version |
|---|---|
| fastapi | **0.110.0** |
| uvicorn | **0.28.0** |
| sqlalchemy | **2.0.28** |
| alembic | >=1.13 |
| pydantic | >=2.6,<3 |
| pydantic-settings | **2.2.1** |
| python-dotenv | 1.0.1 |
| psycopg[binary] | >=3.1 (PostgreSQL) |
| pymysql | 1.1.0 (MySQL driver, present but no MySQL config in repo) |
| redis | >=5.0 (optional; empty `REDIS_URL` ⇒ in-process fallback) |
| passlib | 1.7.4 |
| bcrypt | 4.1.2 |
| python-jose[cryptography] | 3.3.0 |
| python-multipart | 0.0.9 |
| openai | >=1.30 (OpenAI-compatible client) |
| httpx | >=0.27 (dev pins `==0.28.1`) |
| requests | 2.31.0 |
| cryptography | 42.0.5 |
| pytest | >=8 |
| anyio | >=4 |

### Runtime versions (declared in multiple places — see §9 for inconsistencies)

| Where | Python | Node |
|---|---|---|
| `README.md` prerequisites | 3.12+ | 20.9+ |
| `.github/workflows/ci.yml` | 3.12 | 20 |
| `apps/api/Dockerfile` | 3.12-slim | — |
| `apps/web/Dockerfile` | — | 20-alpine |
| Root `Dockerfile` (Render build) | 3.11-slim-bookworm | 22-bookworm-slim |

---

## 2. Repository tree (top-level, with purpose)

```
C:\ASSET
├─ apps/
│  ├─ api/                     FastAPI backend
│  │  ├─ app/
│  │  │  ├─ main.py            app factory, lifespan, error mapping, /health
│  │  │  ├─ cli.py
│  │  │  ├─ agents/            LLM provider, planner, generator, verifier,
│  │  │  │                     judge, moderation, orchestrator, skills
│  │  │  ├─ api/v1/routers/    12 feature routers + aggregator
│  │  │  ├─ core/              settings, security, deps, logging, middleware
│  │  │  ├─ db/                engine/session + declarative Base
│  │  │  ├─ models/            13 SQLAlchemy model modules
│  │  │  ├─ schemas/           Pydantic v2 contracts (incl. artifact, editing,
│  │  │  │                     requirements)
│  │  │  └─ services/          27 business-logic modules
│  │  ├─ alembic/              env.py + versions/ (15 revisions)
│  │  ├─ scripts/              bench_agent, bench_proxy, bench_stream,
│  │  │                        loadtest, probe_thinking
│  │  ├─ tests/                35 pytest modules + conftest
│  │  ├─ requirements/         base.txt, dev.txt (requirements.txt is a shim)
│  │  ├─ alembic.ini, pytest.ini
│  │  ├─ Dockerfile            migration-on-boot API image
│  │  └─ README.md
│  └─ web/                     Next.js App Router frontend
│     ├─ app/                  13 route pages (marketing, auth, dashboard,
│     │                        teacher-studio, public activity, admin, …)
│     ├─ components/           auth, dashboard, layout, legal, studio, ui
│     ├─ lib/                  api.ts, auth.ts, levels.ts, speech.ts
│     ├─ proxy.ts              Next 16 route gating (formerly middleware)
│     ├─ next.config.ts, tsconfig.json, eslint.config.mjs,
│     │  postcss.config.mjs, package.json
│     ├─ scripts/web_speech_smoke.ts
│     ├─ Dockerfile            standalone Next image
│     └─ README.md, AGENTS.md
├─ .github/workflows/          ci.yml, keep-alive.yml, self-improve.yml
├─ docker/space/start.sh       single-container entrypoint (API + web)
├─ docs/                       10 documents incl. this inventory
├─ scripts/                    start-asset.ps1, stop-asset.ps1, launcher/
├─ Dockerfile                  combined API+web image (Render)
├─ docker-compose.yml          Postgres + Redis + API + web (local stack)
├─ .env.example                compose variables (names only in this report)
├─ .dockerignore, .gitignore, .gitattributes
├─ README.md
├─ Start-ASSET.exe, Stop-ASSET.exe   committed Windows launchers
├─ asset.db                    local dev SQLite (git-ignored, not tracked)
└─ cloudflared*.exe/msi        local tunnelling tools (git-ignored)
```

API routers and route counts (decorator scan): `content` 19, `iteration` 14,
`admin` 12, `classroom` 9, `progress` 7, `chat` 6, `users` 6, `auth` 5,
`feedback` 2, `quiz` 2, `agents` 1, `listening` 1.

---

## 3. Application entry points

### Backend
- ASGI app: `app.main:app` (`create_app()` in `apps/api/app/main.py`).
- Dev command: `uvicorn app.main:app --reload --port 8000` from `apps/api`
  (also documented in the module docstring).
- Production command (API image): `alembic upgrade head && uvicorn app.main:app
  --host 0.0.0.0 --port 8000`.
- Single-container command: `docker/space/start.sh` → uvicorn on
  `127.0.0.1:8000` in the background, health-gate, then exec the Next server on
  `0.0.0.0:$PORT`.
- API prefix: `/api/v1` (`settings.api_v1_prefix`).
- System endpoints: `GET /health`, `GET /health/ready`, `GET /`, OpenAPI at
  `/openapi.json`, Swagger UI at `/docs`.

### Frontend
- Next.js App Router; root shell `apps/web/app/layout.tsx`, home page
  `apps/web/app/page.tsx`.
- Dev: `npm run dev` (`next dev`, port 3000).
- Build: `npm run build` with `output: "standalone"`.
- Production: `node server.js` from the standalone bundle (port from `PORT`,
  3000 in the image).
- API access: browser calls same-origin `/api/v1/*`; rewrite in
  `next.config.ts` proxies to `API_BASE_URL` (default `http://127.0.0.1:8000`).
- Route gating: `apps/web/proxy.ts` (Next 16 "Proxy") redirects unauthenticated
  users away from `/dashboard` and `/teacher-studio` based on the
  `asset_auth` cookie; API still enforces authorization.

---

## 4. Dependency & package management

- Backend: pip + split requirement files.
  - `requirements/base.txt` — runtime.
  - `requirements/dev.txt` — `-r base.txt` + pytest/anyio/httpx.
  - `requirements.txt` — backwards-compatible shim that includes `base.txt`.
- Frontend: npm with committed `package-lock.json`; Docker images use `npm ci`.
- No monorepo task runner (no Turborepo/Nx/Makefile); scripts live in each app
  and in root PowerShell launchers.
- CI caches pip keyed on `apps/api/requirements/*.txt` and npm keyed on
  `apps/web/package-lock.json`.

---

## 5. Database & migration configuration

- Settings source of truth: `apps/api/app/core/config.py`
  (`pydantic-settings`, reads process env then `apps/api/.env`).
- Default: `DATABASE_URL=sqlite:///./asset.db` (dev).
- Supported: SQLite (dev/test), PostgreSQL via `postgresql+psycopg://`
  (production). Session pins UTC for server DBs; pool size 5 / overflow 10 /
  recycle 1800 s.
- Dev startup (`app/main.py` lifespan): for SQLite only, `create_all` plus a
  guarded additive `ALTER TABLE` self-heal map (`chat_history`,
  `practice_questions`). Production schema is Alembic-owned.
- Alembic: `alembic.ini` contains a placeholder URL; `alembic/env.py` overrides
  it with `settings.database_url` (or `-x db_url=...`), and wires
  `Base.metadata` for autogenerate.
- 15 revisions, single linear chain, head **`j6f7a8b9c0d1`**
  (`assessment_attempts`). Recent chain:
  `… → f2b3c4d5e6f7 (content jobs) → g3c4d5e6f7a8 (artifact_json) →
  h4d5e6f7a8b9 (versions) → i5e6f7a8b9c0 (publishing) →
  j6f7a8b9c0d1 (assessment attempts)`.
- Container boot applies `alembic upgrade head` for non-SQLite URLs and exits
  on failure; local SQLite skips Alembic.

---

## 6. Test frameworks and commands

### Backend (`apps/api`)
- Framework: **pytest** (+ `anyio` for async, `httpx.ASGITransport`).
- Config: `pytest.ini` → `testpaths = tests`, `addopts = -q`,
  `pythonpath = .`.
- Command: `cd apps/api && pytest`.
- `tests/conftest.py` sets test-only env before importing the app:
  isolated SQLite DB (or an externally supplied `DATABASE_URL`),
  deterministic `SECRET_KEY`, and **`AI_API_KEY=""`** so LLM calls are never
  made in the suite. DB is dropped/recreated per session.
- 35 test modules covering auth, chat, agent platform, evals, classroom,
  content/jobs/artifacts/versioning/publishing, assessment engine + security,
  public sanitisation, infra, admin, listening, requirements, editing.

### Frontend (`apps/web`)
- No unit/E2E framework configured.
- Quality gates are static: `npm run lint` (ESLint 9 + eslint-config-next),
  `npm run typecheck` (`tsc --noEmit`), `npm run build`.
- `scripts/web_speech_smoke.ts` is a standalone smoke script, not a test suite.

### CI (`ci.yml`) executes
1. **API job** on Postgres 16 service: install `requirements/dev.txt`,
   `alembic upgrade head`, `pytest`.
2. **Web job**: `npm ci`, lint, typecheck, build.
3. **Docker job**: builds `apps/api` and `apps/web` images with buildx cache.

---

## 7. Local development (repository evidence)

Prerequisites per README: Node.js 20.9+ and Python 3.12+.

```powershell
# Backend
cd C:\ASSET\apps\api
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements/dev.txt
copy .env.example .env          # then edit values
uvicorn app.main:app --reload --port 8000
# health http://127.0.0.1:8000/health · docs http://127.0.0.1:8000/docs

# Frontend (second terminal)
cd C:\ASSET\apps\web
npm install
copy .env.example .env.local    # optional; defaults to local API
npm run dev                     # http://localhost:3000
```

Shortcuts present in the repo:
- `Start-ASSET.exe` / `Stop-ASSET.exe` — Windows launchers (API + web +
  optional ngrok tunnel).
- `scripts/start-asset.ps1` (`-NoTunnel`, `-Clean`, `-AdminEmail`) and
  `scripts/stop-asset.ps1`; launcher source in `scripts/launcher/`.
- `docker compose up --build` — Postgres 16 + Redis 7 + API (:8000) + web
  (:3000); requires a root `.env` copied from `.env.example`.
- Env file handling: root `.env`, `apps/api/.env`, `apps/web/.env.local` are
  git-ignored. Tracked examples: root `.env.example` and
  `apps/api/.env.example`. `apps/web/.env.example` exists on disk but is
  **ignored** by `apps/web/.gitignore` (`.env*` with no `!.env.example`
  exception), so a fresh clone lacks it.

Frontend environment: `API_BASE_URL` (server-side proxy target),
`DEV_ALLOWED_ORIGINS` (extra tunnel hostnames).
Backend environment (names only): app/db/logging/Redis, JWT + cookie settings,
CORS/admin bootstrap, retention, LLM provider (base URL, key, model, fallbacks,
timeout, thinking toggle, extra body), agent retries/limits, moderation.

---

## 8. Deployment architecture & configuration

### Primary: single Render Docker web service
- Build: root `Dockerfile` (two stages).
  1. `node:22-bookworm-slim` builds the Next standalone bundle.
  2. `python:3.11-slim-bookworm` installs API requirements, copies API code,
     grafts the Node toolchain and the standalone web bundle.
- Runtime: `docker/space/start.sh`
  - refuses to boot in `production` with the dev `SECRET_KEY`;
  - applies Alembic for server DBs;
  - starts uvicorn on `127.0.0.1:8000`;
  - waits for `/health`, then execs Next on `0.0.0.0:$PORT` (7860 fallback).
- Public traffic → Next.js on Render's HTTPS URL → `/api/*` rewritten to the
  internal FastAPI. Documented in `docs/DEPLOY_RENDER.md`.
- Required production env (per docs): `SECRET_KEY`, `AI_API_KEY`,
  `AI_BASE_URL`, `AI_MODEL_NAME`, `AI_DISABLE_THINKING`, `DATABASE_URL`
  (Neon/Supabase Postgres, `postgresql+psycopg://`), `ADMIN_EMAILS`,
  `ENVIRONMENT=production`, `DEBUG=false`, `COOKIE_SECURE=true`.
- Free-tier constraints: 512 MB, sleeps after 15 min idle, ephemeral disk ⇒
  external Postgres required for persistence.
- Custom domain: `assetaihub.ir`; legacy host `asset-wuss.onrender.com`
  permanently redirects via `next.config.ts`.

### Alternative: docker-compose (self-hosted)
Four services (`db`, `redis`, `api`, `web`) with healthchecks; separate
`apps/*/Dockerfile` images; web rewrite baked to `http://api:8000`.

### Automation
- `keep-alive.yml`: pings `https://assetaihub.ir/` every 10 minutes.
- `self-improve.yml`: daily 04:00 UTC (plus manual dispatch) — wakes the
  service, logs in as a cron admin, calls the reflect and eval endpoints.
  Credentials are GitHub Actions repository secrets (not in the repo).
- `ci.yml`: push/PR checks described in §6.

### Git
- Branch: `master` (only local branch; `github/master` remote).
- Remote `github` is configured; **the remote URL embeds a credential**. The
  value is intentionally not reproduced here — see §9.

---

## 9. Gaps, inconsistencies and risks found

1. **Runtime version drift.** README/CI/app images target Python 3.12 and Node
   20/22, but the Render root `Dockerfile` uses **Python 3.11 + Node 22**, while
   `apps/api/Dockerfile` uses Python 3.12 and `apps/web/Dockerfile` uses Node 20.
   There is no `.python-version`/`.nvmrc`/`engines` field to settle it.
2. **Frontend env example not committed.** `apps/web/.env.example` exists on
   disk but is ignored by `apps/web/.gitignore` (`.env*` with no
   `!.env.example` exception), so a fresh clone cannot copy it. Root and API
   examples are tracked correctly.
3. **No frontend tests.** Only lint/typecheck/build gates exist; no unit or E2E
   infrastructure.
4. **Committed binaries.** `Start-ASSET.exe` / `Stop-ASSET.exe` are tracked.
5. **Credential in git remote URL.** The `github` remote stores a token inline;
   rotate it and switch to a credential helper/SSH. (Value not printed.)
6. **Deployment doc drift.** Root `Dockerfile` comments and `start.sh` still
   describe Hugging Face Spaces/port 7860, while the documented target is Render.
   `docs/DEPLOY_RENDER.md` is the authoritative deployment doc.
7. **`docker-compose.yml` orphans.** `pymysql` is installed but no MySQL config
   exists; Redis is optional and unused unless `REDIS_URL` is set.
8. **Scripts undocumented.** `apps/api/scripts/bench_*`, `loadtest.py`,
   `probe_thinking.py` and `apps/web/scripts/web_speech_smoke.ts` are not
   referenced by README/CI.
9. **Source encoding artifacts.** Several comments/config files contain mojibake
   (`�?"`) from mixed encodings; cosmetic but noisy in diffs.
10. **No committed API contract snapshot** (OpenAPI JSON) despite a typed
    frontend client; drift is caught only at runtime/typecheck.
11. **Local dev DB drift.** `asset.db` predates several migrations; SQLite
    self-heal covers only two tables, so stale dev DBs can fail on newer columns.
12. **Health check path mismatch.** Render is documented to health-check `/`,
    while the API exposes `/health` internally; the container entrypoint checks
    the API directly, so this is intentional but easy to misread.

---

## 10. Questions not answerable from the repository alone

1. Which exact commit/image is currently live on `assetaihub.ir`, and is its
   Alembic revision at `j6f7a8b9c0d1`?
2. What are the real production values for `DATABASE_URL`, `AI_BASE_URL`,
   `AI_MODEL_NAME`, `AI_DISABLE_THINKING`, `ADMIN_EMAILS`, and the cron
   account (only names/placeholders are documented)?
3. Who owns the Render service, the custom domain/DNS, and the GitHub Actions
   secrets; what is the rotation policy?
4. Is the free-tier Postgres (Neon/Supabase) backed up, and what is the data
   retention policy in practice?
5. Are there external consumers of the API (mobile clients, research exports)
   that constrain versioning?
6. What is the intended supported Python/Node matrix (see §9.1)?
7. Are the `bench_*`/`loadtest` scripts part of a performance budget, and what
   are the targets in `docs/PERFORMANCE_AND_SCALING.md` measured against?
8. Is there a product owner for the "self-improvement" loop, and what is the
   review process for auto-applied proposals?
