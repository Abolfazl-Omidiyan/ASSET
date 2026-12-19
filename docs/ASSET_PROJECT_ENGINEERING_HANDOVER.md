# ASSET AI — Engineering Handover and Orientation Report (Milestone 0)

**Date:** 2026-12-19
**Repository:** `C:\ASSET`, branch `feature/ai-studio-projects-foundation`, local HEAD `ce35f18`
(handover documentation commit; code HEAD `cd26eef`, Phase 9B UI)
**Scope:** Read-only Milestone 0 baseline. Inspection and documentation only. No code,
migrations, configuration or infrastructure changes; no production or staging data touched;
no `.env` or credential values accessed; `apps/web/AGENTS.md` preserved. The only artifact
produced is this document (committed `ce35f18` on `docs/engineering-handover`).

**Evidence conventions.** Findings are classified VERIFIED, PARTIAL, UNKNOWN or UNRESOLVED.
Earlier drafts used the scale VERIFIED OPEN / VERIFIED RESOLVED / PARTIALLY RESOLVED; the
mapping is VERIFIED OPEN ≈ UNRESOLVED, VERIFIED RESOLVED ≈ VERIFIED, PARTIALLY RESOLVED ≈
PARTIAL. "Verified" means checked against source, tests, Git history, the GitHub API or the
Render API (read-only) on 2026-12-19. Render environment variable **values** were never
read; only service metadata.

**Evidence conventions.** Every status is one of: VERIFIED OPEN, VERIFIED RESOLVED,
PARTIALLY RESOLVED, UNKNOWN, NOT APPLICABLE. "Verified" means it was checked against source,
tests, Git history, the GitHub API or the Render API (read-only) on 2026-12-19. Render
environment variable **values** were deliberately not read; only service metadata was.

**Revision note.** The first draft of this report was written without live access and said
that five commits were unpushed and that infrastructure was unverified. Live read-only access
was then granted and §11, §12, §13, §19 and §20 were rewritten from the API results. §11 is
authoritative wherever an older phrase such as "UNKNOWN (live)" survives elsewhere.

---

## 1. Product overview

ASSET (Autonomous System for Student & Educator Transformation) is an AI-powered English
learning platform for learners, teachers and admins. Its capabilities today:

| Capability | What it actually is | Where |
|---|---|---|
| AI Companion | Streaming chat tutor with quizzes, word-order games, lesson plans, image attachments, browser speech tools, learner memory | `apps/api/app/agents/orchestrator.py`, `apps/web/components/dashboard/CompanionTab.tsx` |
| AI Studio | Teacher tool that turns a prompt into **one structured JSON artifact** (quiz, game, flashcard, lesson, reading, mini-app), validated against per-type schemas and rendered by ASSET's own React components | `apps/api/app/services/studio_generation_service.py`, `apps/web/components/studio/` |
| Educational activities | Playable games (11 playable types, 80-game catalogue), quizzes, exams, flashcards, reading, listening, lessons, proficiency test, spaced-repetition practice | `apps/api/app/games/`, `apps/web/components/games/`, dashboard tabs |
| Project management | Persistent Studio projects with conversation history, rename, delete | `apps/api/app/models/studio_project.py` |
| Preview | In-process `ArtifactRenderer` (no iframe, no bundle) | `apps/web/components/studio/ArtifactRenderer.tsx` |
| Publishing and sharing | Publish a module version → immutable snapshot + `share_token` → public learner page with server-side grading | `apps/api/app/services/publishing_service.py`, `publication_snapshot.py`, router `content.py` |
| Classroom and analytics | Classrooms, enrolments, assignments, attempts, skill mastery, admin console, audit log, agent self-improvement loop | routers `classroom.py`, `progress.py`, `admin.py`, `iteration.py` |

**What ASSET Studio is not, today:** an application builder. It generates data that ASSET's
fixed renderer displays. It does not write source files, build anything, or run tests.

---

## 2. Verified technology stack

| Layer | Verified | Evidence |
|---|---|---|
| Web | Next.js 16.5.1, React 19.3.0, TypeScript strict, Tailwind 4, `framer-motion`, `lucide-react`, `react-markdown`; no Redux/Zustand/React Query | `apps/web/package.json` |
| API | FastAPI, SQLAlchemy, Alembic, psycopg3, Pydantic 2, `python-jose`, `passlib`, OpenAI SDK | `apps/api/requirements/base.txt` |
| Pinned versions | `fastapi==0.110.0`, `sqlalchemy==2.0.28`, `python-jose==3.3.0`, `cryptography==42.0.5`, `bcrypt==4.1.2`, `openai>=1.30` | `apps/api/requirements/base.txt` |
| Database | PostgreSQL in deployments (Neon named in `docs/AI_STUDIO_BUILD_MODE_ARCHITECTURE.md:105` and `docs/DEPLOY_RENDER.md`); SQLite fallback for local dev | `apps/api/app/core/config.py:72` |
| Cache | Redis optional; falls back to an in-process dictionary when `REDIS_URL` is empty | `apps/api/app/core/cache.py` |
| Agent layer | **In-house package `apps/api/app/agents/`** (planner → generator → verifier, skill registry). There is no Hermes Agent framework in the backend. | §7 |
| AI provider | Any OpenAI-compatible endpoint through one shared client | `apps/api/app/agents/providers.py` |
| Hosting | Render; one Docker image containing both Next.js and the API | root `Dockerfile`, `docker/space/start.sh` |
| CI | GitHub Actions: `ci.yml`, `keep-alive.yml`, `self-improve.yml` | `.github/workflows/` |
| Tests | pytest (61 modules), Vitest + Testing Library (13 files), Playwright (2 specs) | `apps/api/pytest.ini`, `apps/web/vitest.config.mts`, `apps/web/playwright.config.ts` |

Version drift worth knowing: CI uses Node 20, `apps/web/Dockerfile` uses `node:20-alpine`, and
the root `Dockerfile` builds with `node:22-bookworm-slim`.

---

## 3. Repository structure

```
C:\ASSET
├── Dockerfile                  # one image: Next standalone + Python API (production and staging)
├── docker/space/start.sh       # entrypoint: migrations, uvicorn on 127.0.0.1:8000, Next on :$PORT
├── docker-compose.yml          # local stack: postgres 16, redis 7, api, web
├── .github/workflows/          # ci.yml, keep-alive.yml, self-improve.yml
├── apps/api/
│   ├── app/main.py             # create_app(), lifespan, health endpoints
│   ├── app/api/v1/routers/     # auth, users, chat, content, studio, quiz, classroom,
│   │                           # progress, listening, iteration, feedback, admin
│   ├── app/agents/             # llm, providers, orchestrator, planner, generator, verifier,
│   │                           # requirements, skills, moderation, judge
│   ├── app/services/           # studio_*, chat_*, content_*, publishing, publication_snapshot …
│   ├── app/models/             # 20+ SQLAlchemy models incl. StudioProject, StudioJob, StudioJobEvent
│   ├── app/games/              # catalogue, contracts, game_specs
│   ├── app/deployment/         # startup.py, staging_guard.py
│   ├── alembic/versions/       # 19 revisions, head n0a1b2c3d4e5_studio_project_requirements
│   └── tests/                  # 61 test modules
├── apps/web/
│   ├── app/                    # 14 routes (see §4.1)
│   ├── components/studio/      # Studio UI (Phase 9B two-panel workspace)
│   ├── components/dashboard/, games/, ui/, auth/, layout/, legal/
│   ├── lib/api.ts              # API client + SSE stream client (1466 lines)
│   ├── e2e/                    # ai-studio.spec.ts, dashboard-chat.spec.ts
│   └── AGENTS.md               # auto-generated by `next dev`; preserve as-is
├── docs/                       # architecture, inventory, deploy runbooks, Phase 9A proposal
└── scripts/                    # Windows launcher (start/stop-asset.ps1, launcher sources)
```

Notable tracked files: `Start-ASSET.exe` and `Stop-ASSET.exe` are committed although
`.gitignore` lists `*.exe` (see §15).

---

## 4. Frontend architecture

### 4.1 Routing

| Route | File | Gating |
|---|---|---|
| `/` | `app/page.tsx` | public |
| `/login`, `/signup` | `app/login/page.tsx`, `app/signup/page.tsx` | public |
| `/dashboard` | `app/dashboard/page.tsx` (848 lines) | proxy + client check |
| `/ai-studio`, `/ai-studio/[projectId]` | `app/ai-studio/page.tsx`, `[projectId]/page.tsx` | proxy + client role check (teacher/admin) |
| `/teacher-studio` | `app/teacher-studio/page.tsx` | server redirect to `/ai-studio` |
| `/classroom`, `/improvements`, `/admin`, `/proficiency-test` | respective `app/*/page.tsx` | client check only |
| `/public/activities/[token]` | `app/public/activities/[token]/page.tsx` | public by design |
| `/about`, `/terms`, `/privacy` | respective pages | public |

All API traffic goes through a single rewrite, `/api/:path*` → `API_BASE_URL`
(`apps/web/next.config.ts`).

### 4.2 Authentication

- Access JWT (30 min TTL) and user profile are stored in `localStorage`
  (`asset_tokens`, `asset_user`) — `apps/web/lib/auth.ts`.
- Refresh token is an httpOnly cookie `asset_refresh`, rotated by
  `auth_service.refresh_credentials`.
- A non-httpOnly marker cookie `asset_auth=1` drives the route gate in `apps/web/proxy.ts`.
  The gate is cosmetic: it is bypassable by setting the cookie, and its own comment says the
  API is the real enforcement point.
- 401 → single-flight refresh and one retry (`refreshExpiredSession`, `apps/web/lib/api.ts`).

### 4.3 AI Studio UI (Phase 9B, commit `cd26eef`)

The two-panel workspace exists and is UI-only:

| Piece | File |
|---|---|
| Layout composer | `components/studio/StudioWorkspace.tsx` (`grid-cols-[minmax(340px,400px)_1fr]`) |
| Left panel: chat, history, rename, publish | `StudioAgentPanel.tsx`, `ProjectHistoryNav.tsx` |
| Right panel: empty / building / ready / failed, Refresh, Fullscreen, Structure toggle, version history | `AppEnvironment.tsx` |
| Preview state machine | `previewState.ts` (`derivePreviewState`, `buildingSteps`) |
| Title derivation and prompt hand-off | `projectTitle.ts` (`deriveProjectTitle`, 48-char truncation) |
| Server state, streaming, reconnect, restore | `StudioProjectLoader.tsx` |
| Rendering | `ArtifactRenderer.tsx` |

Verified behaviours:

- Title is derived from the first request and never overwrites an explicit title
  (`StudioProjectLoader.test.tsx`).
- Building state shows only observed steps and no fake percentage (asserted in `e2e/ai-studio.spec.ts`).
- `ready` requires a real artifact; a failure after an existing artifact becomes a warning.
- Fullscreen is a CSS toggle, not the Fullscreen API.
- Below `lg` the two panels become a Chat/Preview toggle.
- Messages are plain text; no markdown in Studio chat.

### 4.4 Preview and artifact rendering

`ArtifactRenderer.tsx` dispatches on `artifact.type` in-process:

- `flashcard` → inline `Flashcards`.
- `game` → `LegacyGame` (schema v1) or `GameV2` + `renderers.tsx` after `validateGameArtifactV2`.
- `quiz`, `exam` → read-only lists.
- anything else → mini-app vocabulary list plus a `<pre>` dump of the `visual` JSON.

There is **no iframe, no separate origin and no built bundle**. Comments in `previewState.ts`
and `AppEnvironment.tsx` reference a future Builder with a bundle URL ("Phase 9C+").

### 4.5 API integration and streaming

- `lib/api.ts` `request<T>()`: same-origin fetch, Bearer token, `ApiError`, `describeError`.
- `streamRequest`: hand-over fetch-stream SSE parser (POST + Authorization, which `EventSource`
  cannot do), 35 s silence watchdog, 4 s check interval.
- Studio resume: learns the job id from `x-studio-job-id`, re-POSTs to
  `/studio/jobs/{id}/stream` with `Last-Event-ID` up to 4 times, then `recoverFromJob` replays
  `GET /studio/jobs/{id}/events?after=seq` so the durable failure is reported
  (`lib/__tests__/stream.test.ts`).
- Sends carry a `crypto.randomUUID()` idempotency key.
- Page reload: `StudioProjectLoader` calls `api.studio.activeJob` and resumes from
  `studio:lastEvent:{jobId}` in `localStorage`.
- Companion chat has **no** resume; a cut stream surfaces as an error.

### 4.6 State management and design system

Plain `useState`/`useRef`/`useCallback`; `useSyncExternalStore` for theme and sidebar only.
No shared cache. Design tokens are CSS variables in an `@theme` block in `app/globals.css`
with a `.dark` class variant; primitives in `components/ui/` (Button, Badge, Card, Field,
Segmented, Alert, Skeleton, Spinner …). No shadcn/Radix. `Button` primary uses a hard-coded
gradient rather than a token.

---

## 5. Backend architecture

- **Entrypoint:** `app/main.py` `create_app()`. Lifespan: SQLite `create_all` fallback, mark
  stale `ContentJob`s failed, `studio_job_service.recover_jobs()`. `AgentNotConfigured` → 503,
  `AgentError` → 502.
- **Middleware:** `app/core/middleware.py` `RequestContextMiddleware` (pure ASGI so it does not
  buffer SSE), `X-Request-ID`, structured logging (`app/core/logging.py`), CORS from settings.
- **Auth:** JWT HS256 (`app/core/security.py`), `get_current_user` and `require_role`
  (`app/core/deps.py`), refresh rotation (`app/services/auth_service.py`), bootstrap admin via
  `ADMIN_EMAILS` or `python -m app.cli promote`.
- **Routers:** 12, mounted under `settings.api_v1_prefix`.
- **Studio endpoints** (`app/api/v1/routers/studio.py`): `POST /projects/{id}/stream`,
  `POST /jobs/{job_id}/stream`, active job, job and event reads, projects CRUD, versions list /
  get / restore.
- **Publishing** (`app/api/v1/routers/content.py`): `publish_module`, `unpublish_module`,
  `get_share`, public activity, game round and assessment submission (teacher/admin gated).
- **Execution model:** modular monolith. Studio work runs in daemon threads **inside the API
  process** (`studio_job_service.start_job_thread`); there is no separate worker process or
  queue. Jobs are made durable through database leases, not through a broker.
- **Execution surface:** zero `subprocess`, `os.system`, `os.popen`, `exec(` or `eval(` in
  `apps/api/app` (grep verified). The API has never executed generated code.

---

## 6. Database and migration architecture

- 19 Alembic revisions; head `n0a1b2c3d4e5_studio_project_requirements`.
- Studio tables: `StudioProject` (`owner_id`, nullable unique `content_module_id`, unique
  `chat_session_id`, `requirements_json`, status), `StudioJob`, `StudioJobEvent`.
  `StudioJob` has a partial unique constraint `uq_studio_jobs_active_key` (one active job per
  project) and events are unique on `(job_id, seq)` — `app/models/studio_job.py`.
- Content tables: `ContentModule` (unique `share_token`), `ContentModuleVersion`
  (`uq_module_version`), `ModuleQuestion`, `ContentJob`.
- Migrations run **on container boot**: `docker/space/start.sh` runs `alembic upgrade head`
  against whatever `DATABASE_URL` points at. Staging is the exception: `app/deployment/startup.py`
  → `staging_guard.run_staging_migrations`, which fails closed unless
  `ENVIRONMENT=staging`, `STAGING_MIGRATIONS_ENABLED=true`, and the connected database name and
  host match `STAGING_EXPECTED_DATABASE` / `STAGING_EXPECTED_HOST`, all on the same connection
  Alembic then uses.
- CI runs `alembic upgrade head` and `alembic check` on a fresh Postgres 16 service, and pytest
  runs against Postgres there. Locally the default `DATABASE_URL` is SQLite.
- **Gap (VERIFIED OPEN):** production has no identity guard before boot-time migration; only
  staging does.

---

## 7. Agent Core architecture

There is no Hermes integration. Searches of `apps/api/app` and `apps/web/src` find "hermes"
only in the `package-lock.json` (unrelated React Native tooling) and in
`docs/ARCHITECTURE_AND_IMPROVEMENT_PLAN.md`, which describes a legacy Next.js route
`apps/web/app/api/hermes/generate/route.ts` that no longer exists.

What exists, in `apps/api/app/agents/`:

| Module | Role |
|---|---|
| `providers.py` | `get_client()` → one cached `OpenAI` client; `AgentError`, `AgentNotConfigured` |
| `llm.py` | `complete`, `complete_json`, `stream`; transient-error detection, exponential backoff with jitter (30 s cap), `Retry-After` honoured (60 s bound), model failover on retired models, `provider_error_code`, `TurnControl` deadline |
| `orchestrator.py` | Companion turns (`tutor_turn`, `stream_tutor_reply`, `image_tutor_reply`), `build_module` (plan → generate → verify, one repair regeneration) |
| `planner.py` | `analyze_requirements`, `plan` |
| `generator.py` | Artifact JSON generation with strict system prompt |
| `verifier.py` | Deterministic repairs, schema and content validation, scoring, optional LLM review (`ENABLE_LLM_VERIFIER`, default off) |
| `requirements.py` | `RequirementState`: regex extraction, merge, clarification policy, fingerprint, `decide_action` |
| `skills.py` | Skill registry: `word_order`, `lesson_plan`, `quiz`, `math_drill`, `vocab`, `reading`, `transform`, `fill_blank`, `tutor` |
| `moderation.py` | Local whole-word denylist on prompts and payloads |
| `judge.py` | LLM adjudication of alternative word-order answers |

**Agent capabilities that do not exist:** file read/write, shell, dependency installation,
build execution, test execution. The agent has no tools in the tool-calling sense; it emits
JSON that ASSET validates. Tool-execution permissions are therefore NOT APPLICABLE today.

---

## 8. AI provider architecture

- One endpoint and one key: `settings.ai_base_url` and `settings.ai_api_key`
  (`app/core/config.py:132-133`), consumed by the single client in `providers.py`.
- Separation is **by model name only**: `ai_model_name`, `ai_tutor_model_name`,
  `ai_vision_model_name` + fallbacks. There is no separate Studio key, endpoint or quota.
- Reliability: `_is_transient_error` retries only timeouts, transport errors, 408, 429 and 5xx;
  `provider_error_code` maps 429 → `provider_rate_limited`, 503 → `provider_capacity`,
  408 → `provider_timeout`, other 5xx → `provider_unavailable`, HTTP status taking precedence
  over message text (`llm.py:146-172`).
- Cost guard: `observability.check_ceiling`, `max_daily_agent_calls=300`.

**Discrepancy (VERIFIED OPEN):** `docs/AI_STUDIO_BUILD_MODE_ARCHITECTURE.md` §2.2 says
`providers.py` exposes "three logical providers (Companion/Studio/Shared multimodal) via
settings". The code does not support that: separation is model-name routing on one credential.
A Studio outage therefore still shares fate with Companion.

Credentials are managed manually by the owner. Nothing in this report read any credential.

---

## 9. Current AI Studio architecture

### 9.1 Lifecycle

1. `POST /studio/projects/{id}/stream` (`studio.py:273-294`): auth, `check_ceiling`,
   `create_or_get_job`, return the SSE response.
2. `create_or_get_job` (`studio_job_service.py:120-237`): locks the project row `FOR UPDATE`,
   idempotency lookup, one-active-job enforcement (409), persists the user message and the job,
   appends `status: accepted`, starts the worker thread.
3. `_claim_job` (lease 900 s) and `_LeaseHeartbeat` (renew every 30 s); `_reconcile_before_execution`
   detects already-committed results so recovery never double-generates.
4. `studio_generation_service.process_message` (`:878-915`): merge and persist requirements,
   then route to `_initial_generation`, `_regenerate`, `_confirm` or `_revision`.
5. `orchestrator.build_module`: plan → generate (`complete_json`) → verify, one regeneration
   with verifier errors fed back.
6. Moderation on prompt and payload; persistence through `content_service.create_module`,
   `version_service.create_version` or `edit_service` (optimistic `expected_version_id`).
7. Worker maps the result to durable events (`plan`, `clarification`, `artifact`, `version`,
   `preview_ready`, `delta`, `error`, `done`) and finishes the job as `succeeded`, `failed` or
   `awaiting_clarification`.
8. `_job_stream_response` (`studio.py:83-161`): producer thread polls `iter_job_events` every
   0.5 s, `: ping` every 10 s, `stream_reconnect` event with the resume sequence if the
   producer dies before a terminator, `X-Studio-Job-ID` header.

### 9.2 Producible artifact types

`_SUPPORTED_MODULE_TYPES` = quiz, game, lesson, reading, flashcard, mini_app. Listening and
video bypass the LLM through curated catalogues (`_deterministic_initial`). Game schemas:
legacy v1 and `GameArtifactV2` (`app/schemas/game.py:235-250`, `extra="forbid"`, four round
types: choice, text entry, ordering, matching). Of the renderer vocabulary in
`app/games/contracts.py`, only those four are `"implemented"`; classification, grid, hangman,
span selection, memory, speech, dialogue and wheel are `"planned"`.

### 9.3 Build mode

**VERIFIED OPEN — not implemented.** Greps of `apps/api` and `apps/web` for build mode,
builder, vite, sandbox, tsx and source-file generation return nothing relevant. No
`STUDIO_BUILDER_ENABLED` setting, no `kind` column on `StudioProject`, no `apps/builder/`.
Commit `cd26eef` ("Phase 9B two-panel workspace") changed 17 web files only. The platform
currently states the opposite policy in `requirements.py:444-453` (`platform_notes`): it
"does not run model-written HTML or JavaScript in the app".

---

## 10. Project and conversation persistence

- Studio conversations are `ChatHistory` rows bound to the project's `chat_session_id`.
  `studio_project_service` scopes everything through `_project_or_404(project_id, user)`.
- Companion endpoints refuse Studio sessions: `chat_service.reject_studio_session`, called
  first in `chat.send_message`; `test_chat_session_isolation.py`.
- Requirement state is stored in `StudioProject.requirements_json` and merged on every
  message **before** routing (`process_message:894-897`, `_initial_generation:345-378`).
- Clarification: only a missing `artifact_type` raises a question; after two rounds defaults
  are approved and generation proceeds (`requirements.py:263-269`).
- Deletion is FK-safe (`6c60002`, `test_studio_deletion.py`); job creation locks the project
  row to serialise against deletion.
- Version history: immutable `ContentModuleVersion` rows; restore creates a new version
  (`studio_version_service.restore_version`).
- Companion sessions: `list_sessions`, `get_history`, `add_message`, `delete_session` all
  filter on `learner_id`.

---

## 11. Deployment and infrastructure architecture

Source: Render API (`/v1/services`, `/v1/services/{id}/deploys`, `/v1/services/{id}/custom-domains`,
`/v1/postgres`, `/v1/owners`, `/v1/projects`) and the GitHub API, read-only, 2026-12-19.

### 11.1 Workspace inventory (complete)

Workspace `My Workspace` (`tea-dbae98vbtjjs73eqqkk9`), one project `My project`
(`prj-dbaegefbtjjs73ernbp0`). **Exactly two web services and one database exist.**

| Resource | ID | Facts |
|---|---|---|
| **ASSET** (production) | `srv-dbag948m7kps738o7vfg` | Branch `feature/ai-studio-projects-foundation`, **`autoDeploy=yes`**, plan **free**, region Oregon, 1 instance, Docker root `Dockerfile`, created 2026-10-18. Domains `assetaihub.ir` and `www.assetaihub.ir` (verified), `asset-wuss.onrender.com` |
| **asset-staging** | `srv-dcgq4sq9lscs73dkvnm0` | Branch `master`, `autoDeploy=no` (manual/API), plan **free**, region Oregon, 1 instance, created 2026-12-15. `https://asset-staging.onrender.com`, no custom domain |
| **asset-staging-db** | `dpg-dcgq2qom7kps739itk60` | Render Postgres 16.16, plan **free**, no HA, no pool, database `asset_staging`, **`expiresAt` 2027-01-14** |
| Production database | — | Not on Render (external, reported as Neon in the docs). Cannot be inspected with this access. |

- **ASSET-1: NOT APPLICABLE in this workspace.** No third service exists under this Render
  workspace. If ASSET-1 exists it is in another workspace or account, or has been deleted.
  It was not modified.
- Both services allow `0.0.0.0/0` at the service level. The staging database reports an empty
  IP allow list, which on Render normally means open to all IPs behind password auth —
  confirm in the dashboard.
- No disks are attached (disks endpoint returned no entries). No object storage, Redis or
  background worker exists in the workspace.
- **Infrastructure as code: none.** No `render.yaml`; everything is dashboard/API-defined.

### 11.2 What is deployed where (critical)

| Environment | Live deploy | Commit | Contains Phase 8H fixes? | CI result for that commit |
|---|---|---|---|---|
| Production `ASSET` | `dep-dcj1cg3l550s73bcpoo0`, 2026-12-19 05:31Z | `524724f` (merge of `master` into the feature branch) | **No** | **API job failed** ("Tests (against Postgres)"); web and docker jobs passed |
| Staging `asset-staging` | `dep-dcja1dmq1p3s73fohmt0`, 2026-12-19 15:21Z | `5076fd8` (merge of the feature branch into `master` "for staging acceptance (Phase 8H)") | **Yes** | **All jobs passed** |

Git reconciliation after `git fetch`:

- Remote `master` contains `5076fd8`, which merges the three Phase 8H commits (`437b26a`,
  `17685fe`, `c88d180`). Local `master` equals remote `master`.
- Remote `feature/ai-studio-projects-foundation` is still at `524724f` — it does **not**
  contain the Phase 8H commits.
- Local HEAD is 5 commits ahead of the remote feature branch. Three of those (`437b26a`,
  `17685fe`, `c88d180`) are on GitHub only through `master`. Two — `93ca9bc` (Phase 9A
  document) and `cd26eef` (Phase 9B UI) — **exist on no remote branch** and have never run in CI.
- **Pushing the feature branch would immediately auto-deploy to production**: the Phase 8H
  fixes plus the untested Phase 9B UI, with no CI gate. Do not push that branch until this
  is decided (§19.1).
- Branch divergence: `master` has three staging merge commits the feature branch lacks; the
  feature branch has 9A/9B that `master` lacks. The environments track different branches.

### 11.3 Operational signals (GitHub Actions, last runs)

| Workflow | Observation |
|---|---|
| `CI` on `master` | Passed at `5076fd8`, `0ebc7d0`, `ab941d6` |
| `CI` on feature PR head `524724f` | **Failed** (API tests on Postgres). This is the commit production runs. |
| `Keep Render awake` (every 10 min) | 21 success, 9 failure in the last 30 runs — production sleeps through roughly 30% of pings |
| `self-improve` (daily cron) | 6 failure, 4 cancelled in the last 10 — **never succeeds** |
| Branch protection | **None available** (private repository on a free plan; the API refuses to configure it) |
| Open pull requests | None |

### 11.4 Remaining repository-only facts

- Topology: one image per service — Next.js public on `$PORT`, FastAPI on `127.0.0.1:8000`,
  user `asset` (UID 1000). Web and API share a container, network namespace and environment.
- Background execution: in-process threads only; the self-improvement loop is a GitHub cron
  with stored admin credentials.
- Domains in code: `assetaihub.ir`, `asset-wuss.onrender.com` (redirected), dev tunnels.
- TLS: Render-managed for the verified custom domains (not separately checked).

---

## 12. Test and CI architecture

### 12.1 Runs performed for this handover

| Suite | Command | Result |
|---|---|---|
| Web unit | `npx vitest run` (`apps/web`) | **105 passed, 13 files, 0 failed** |
| API unit | `python -m pytest -q` (`apps/api`) | **533 passed, 9 skipped, 0 failed, exit code 0** (61 modules) |
| Playwright E2E | not run locally (needs a dev server) | not executed here; passes in CI at `5076fd8` |

Caveats on the API run: the repo's `venv` has no pytest installed, so the system interpreter
was used. That interpreter has `fastapi 0.168.1` and `sqlalchemy 2.1.10`, not the pinned
`0.110.0` / `2.0.28`, and it ran on SQLite, not Postgres. CI is the authoritative run.

### 12.2 What CI does (`.github/workflows/ci.yml`)

- Triggers: push to `main`/`master`, and pull requests. **Pushes to the feature branch do not
  trigger CI.**
- `api`: Python 3.12, `pip install -r requirements/dev.txt`, `alembic upgrade head`,
  `alembic check`, `pytest`, against a `postgres:16-alpine` service.
- `web`: Node 20, `npm ci`, lint, typecheck, `npm test`, `npm run test:e2e`, `npm run build`.
- `docker`: builds root, API and web images (no push).

### 12.3 Coverage map

| Area | Tests |
|---|---|
| Studio generation, jobs, projects, deletion, failure classification, reliability, requirements | `test_studio_*.py` |
| LLM failover, JSON retry, stream liveness | `test_llm_failover.py`, `test_llm_json_retry.py`, `test_stream_liveness.py` |
| Publishing, snapshots, public sanitisation | `test_publishing*.py`, `test_publication_snapshot.py`, `test_public_*.py` |
| Access control, staging guard, DB lifecycle | `test_assessment_security.py`, `test_content_access_security.py`, `test_staging_guard.py`, `test_postgres_schema_lifecycle.py` |
| Studio UI, SSE client, preview state, title | `apps/web/components/studio/__tests__/*`, `lib/__tests__/stream.test.ts` |
| Studio and chat flows in a browser (all API calls mocked) | `e2e/ai-studio.spec.ts` (8), `e2e/dashboard-chat.spec.ts` (6) |

Not unit-tested: `CompanionTab`, the dashboard page, `AppShell`, `lib/auth.ts`, and the
flashcard/quiz/exam paths of `ArtifactRenderer`. Playwright never talks to a real backend, so
**no automated test exercises the real provider or the real Render environment.**

---

## 13. Known historical problems and current status

Legend: VERIFIED OPEN · VERIFIED RESOLVED · PARTIALLY RESOLVED · UNKNOWN · NOT APPLICABLE.

"Resolved in code" means the implementation and tests exist locally and in the API suite
(533 passed). Deployment status of the Phase 8H work is settled: **staging runs it and
passed CI; production does not run it** (§11.2).

### 13.0 Access used

GitHub API and Render API, read-only, plus `git fetch`. Render environment variable values
were not read. The production database (external) was not inspected.

### A. AI Studio generation reliability

| Issue | Status | Evidence |
|---|---|---|
| Project created, no application; empty preview and history | PARTIAL — root cause established | False-success guards exist (`studio_job_service.py:543-560` converts a result with missing module/version to `artifact_persistence_failed`); fixed in `cb7d326`, `437b26a`. Running on staging (CI green at `5076fd8`); **not deployed to production**. |
| **Root cause of the production reliability class (established)** | VERIFIED | The commit production runs (`524724f`) fails CI on exactly this: `tests/test_studio_generation.py::test_revision_creates_new_version_and_preserves_old` — a revision emits events `['status','status','error','done']` with **no `version` event**, so conversational revisions never produce history (CI log, run 50447561242, job 155658124557, 2026-12-19). Fixed by `cb7d326` (revision `RequirementState` persistence) + `437b26a` (revision crash guard); both are on `master`/staging, absent from the production branch. |
| Generic agent errors | VERIFIED RESOLVED (code) | `_classify_generation_error` (`studio_generation_service.py:197-243`); typed codes persisted as `studio_error` messages; `test_studio_failure_classification.py` |
| Cannot tell which stage failed | PARTIALLY RESOLVED | Failure codes distinguish provider, validation, verification, database and persistence. There is no per-stage trace surfaced to the user beyond the code. |
| Unnecessary clarification questions | VERIFIED RESOLVED (code) | Only missing `artifact_type` prompts; two-round cap; `57ef28c`, `d870106` |
| Requirements not preserved across messages | VERIFIED RESOLVED (code) | Merge-before-route, `requirements.py:185-244`; `test_studio_requirements*.py` |
| Requirement-state persistence | VERIFIED RESOLVED (code) | `StudioProject.requirements_json`; migration `n0a1b2c3d4e5` |
| Generation/revision routing | VERIFIED RESOLVED (code) | `process_message` dispatch; `_revision` crash fixed in `437b26a` |
| Provider errors | VERIFIED RESOLVED (code) | §8 |
| Verification failures | VERIFIED RESOLVED (code) | `17685fe` logs verification issues; `c88d180` returns field-level typed-game errors |
| Database transaction / rollback masking | VERIFIED RESOLVED (code) | `safe_rollback` (`app/db/session.py`); `SQLAlchemyError` precedes provider classification; `d223529` |
| Durable job completion | VERIFIED RESOLVED (code) | Lease, heartbeat, `recover_jobs`, `_reconcile_before_execution`, `worker_crashed`; `7b46cb5` |
| SSE disconnect and reconnect | VERIFIED RESOLVED (code) | Server keepalive + `stream_reconnect`; client resume ×4 + `recoverFromJob`; `stream.test.ts`, e2e "refresh reconnects" |
| Error classification (Phase 8G/8H) | PARTIALLY RESOLVED | Implemented, unit-tested, and green in CI on Postgres at `5076fd8` on staging. No commit or document labelled "8G" exists in history; the work appears as 8H commits. **Not deployed to production.** |
| False-success prevention | VERIFIED RESOLVED (code) | Guards at `job_service.py:543-560`, `_initial_generation:466-475`, `_deterministic_initial:295-305`; `_finish_job` commits only if RUNNING and lease-owned |

### B. AI provider reliability and latency

| Issue | Status | Evidence |
|---|---|---|
| 503 / capacity errors misreported | VERIFIED RESOLVED (code) | `provider_error_code`; `test_llm_failover.py` |
| Rate limiting, `Retry-After` | VERIFIED RESOLVED (code) | `_retry_after_seconds`, bounded 60 s |
| Long provider response times | PARTIALLY RESOLVED | Deadline control (`agent_turn_deadline_s=600`) and stream silence detection exist; latency itself is provider-dependent |
| Render cold starts | VERIFIED OPEN | Both services are on the free plan. The keep-alive cron fails in 9 of its last 30 runs, so production still sleeps regularly |
| Provider errors reduced to generic Studio failures | VERIFIED RESOLVED (code) | `_safe_error`, typed codes |
| Rollback protocol masking provider failure | VERIFIED RESOLVED (code) | `d223529`, classifier precedence |
| Separate Studio / Companion / multimodal provider configuration | PARTIALLY RESOLVED | Model names are separate; key, endpoint and client are shared (§8) |

### C. Project and conversation isolation

| Issue | Status | Evidence |
|---|---|---|
| Studio and Companion conversation isolation | VERIFIED RESOLVED (code) | `reject_studio_session`; `test_chat_session_isolation.py`; e2e project-switch test |
| Project ownership | VERIFIED RESOLVED (code) | `_project_or_404` on every service and route; job context validation `invalid_job_context` |
| Deletion safeguards | VERIFIED RESOLVED (code) | `6c60002`; project row lock in job creation; `test_studio_deletion.py` |
| Persistent chat sessions | VERIFIED RESOLVED (code) | Companion session restore; Studio `ChatHistory` per project |
| Durable Studio jobs | VERIFIED RESOLVED (code) | §9.1 |
| SSE reconnection | VERIFIED RESOLVED (code) | §4.5 |
| Project version history | VERIFIED RESOLVED (code) | `studio_version_service` |

### D. Studio architecture limitation

**VERIFIED OPEN.** The artifact-renderer design is the current and only Studio pipeline. No
replacement exists, so there is nothing to be backward compatible with yet.

### E. Deployment and data safeguards

| Item | Status | Evidence |
|---|---|---|
| Staging identity check before migrations | VERIFIED RESOLVED (code) | `app/deployment/staging_guard.py`, `8fefa7e`; `test_staging_guard.py` |
| Production identity check before migrations | VERIFIED OPEN | `start.sh` runs `alembic upgrade head` against `DATABASE_URL` with no verification. Production auto-deploys from a feature branch, so every push runs a boot-time migration on the production database unattended |
| Production/staging separation | PARTIALLY RESOLVED | Services and databases are separate (§11.1). **Branch discipline is inverted**: production tracks a feature branch with auto-deploy on; staging tracks `master` with manual deploys |
| Staging database lifetime | VERIFIED OPEN | `asset-staging-db` is a free Render Postgres that **expires 2027-01-14** |
| Production runs a commit with failing CI | VERIFIED OPEN | Live commit `524724f`; API tests failed on Postgres (§11.3) |
| Isolation of existing data during the builder work | NOT APPLICABLE | No builder changes exist yet; Phase 9A proposes additive-only migrations |
| ASSET-1 second service | NOT APPLICABLE (this workspace) | Only `ASSET` and `asset-staging` exist under this Render workspace; no third service. Nothing was modified. If it exists elsewhere it needs separate identification |

---

## 14. Existing technical debt

1. **Work that exists on no remote branch.** `93ca9bc` (Phase 9A document) and `cd26eef`
   (Phase 9B UI) are local only and have never run in CI. The Phase 8H fixes are on GitHub
   only through `master`, not on the feature branch (§11.2).
2. **Production tracks a feature branch with auto-deploy on**, while staging tracks `master`
   with manual deploys. Any push to the feature branch reaches production without CI.
3. **Monolithic container.** Web and API share a process space, memory budget and secrets; a
   web memory spike can take down SSE streams and job workers.
4. **In-process job threads.** Correct but bound to one instance; no horizontal scaling and no
   work queue. A builder will need a real queue or a pull model.
5. **No infrastructure as code.** Environment configuration lives in the Render dashboard.
6. **Boot-time migrations in production** with no identity gate.
7. **No real-environment tests.** E2E mocks every API call; nothing exercises provider,
   Postgres-on-Render, or Neon behaviour automatically.
8. **Local tooling drift.** `venv` lacks pytest; system libraries differ from pins; Node
   version differs between CI (20) and the root image (22).
9. **Large components.** `app/page.tsx` (1350 lines), `CompanionTab.tsx` (1193),
   `lib/api.ts` (1466), `dashboard/page.tsx` (848).
10. **Stale documentation.** `apps/web/README.md` still describes a "project picker"; Phase 9A
   doc overstates provider separation and playable spec counts differ between documents
   (11 playable specs in code vs "8" in the Phase 9A doc).
11. **Inconsistent phase numbering.** `docs/ARCHITECTURE_AND_IMPROVEMENT_PLAN.md` "Phase 9A/9B"
   means UI design system; Git "Phase 9A/9B" means AI Studio.
12. **Owner preview leaks raw JSON.** The Structure toggle shows the artifact including
    answer keys; the mini-app Rendered view prints `visual` JSON.
13. **Legacy game schema v1** still supported alongside V2.
14. **Optional Redis never deployed**; rate limits and caches are per process.

---

## 15. Security concerns

| # | Concern | Severity | Evidence |
|---|---|---|---|
| S1 | Access token in `localStorage` — readable by any XSS | Medium | `apps/web/lib/auth.ts` |
| S2 | No Content-Security-Policy or security headers configured | Medium | `next.config.ts` has no `headers()` |
| S3 | `/admin`, `/classroom`, `/improvements`, `/proficiency-test` not in the proxy matcher; client-side redirect only (API still enforces roles) | Low–Medium | `apps/web/proxy.ts` |
| S4 | Route-gate cookie `asset_auth` is forgeable | Low (by design, documented) | `apps/web/proxy.ts` |
| S5 | Outdated pinned dependencies: `python-jose 3.3.0`, `cryptography 42.0.5`, `fastapi 0.110.0`, `passlib 1.7.4`. Not audited here; run `pip-audit` and check advisories | Unknown – verify | `requirements/base.txt` |
| S6 | Committed Windows binaries `Start-ASSET.exe`, `Stop-ASSET.exe` despite `*.exe` in `.gitignore`; source is `scripts/launcher/AssetLauncher.cs` | Low–Medium (supply-chain hygiene) | `git ls-files` |
| S7 | The Git remote URL in `.git/config` embeds userinfo in plain text (value not inspected). The access token supplied for this handover was **not** written into the remote or any file, and was passed per command only | Low–Medium | `git remote -v` (redacted) |
| S8 | Web and API share one container: one compromised process exposes all environment secrets | Medium | root `Dockerfile` |
| S9 | Denylist moderation is weak for user-facing generation | Medium (documented in Phase 9A T7) | `moderation.py` |
| S10 | Owner preview grades legacy games locally against the embedded answer key; Structure view exposes answers | Low (teachers only) | `ArtifactRenderer.tsx`, `AppEnvironment.tsx` |
| S11 | Production migration runs against whatever `DATABASE_URL` holds, no identity check, and production auto-deploys unattended | **High** | `docker/space/start.sh`, §11.1 |
| S12 | CI cron workflows authenticate with stored admin credentials (`ASSET_CRON_*` secrets); the workflow that uses them has never succeeded | Low | `.github/workflows/self-improve.yml` |
| S13 | No branch protection possible on this plan; nothing prevents a direct push to `master` or the production branch | Medium | §11.3 |
| S14 | Access credentials for GitHub and Render were transmitted in a chat message. Treat them as exposed: rotate both when this onboarding is complete | Medium (process) | — |

---

## 16. Features already implemented

Verified in source and covered by tests:

- JWT auth with refresh rotation, bootstrap admin, role guard, user export and erasure.
- AI Companion: streaming chat, sessions, quizzes, word-order games, lesson plans, image
  attachments, speech tools, latency metrics, feedback, learner memory.
- AI Studio: persistent projects, prompt-first creation, title derivation and rename,
  two-panel workspace, project history, streaming with resume and reload recovery, progress
  stages, failure states with draft preservation.
- Artifact generation for six LLM types plus deterministic listening/video, with typed error
  classification, bounded retries, backoff, failover, false-success guards and durable jobs.
- Version history and restore; publish/unpublish with immutable snapshots and share tokens;
  public learner page with server-side grading and answer-key stripping.
- Games: 11 playable V2 mechanics with accessible keyboard support; 80-game catalogue.
- Classroom, progress, spaced repetition, proficiency test, admin console, audit log,
  retention purge, cost ceilings, rate limiting.
- CI on Postgres with Alembic consistency checks; three Docker images; EN-only i18n scaffold;
  dark/light theme.

## 17. Features partially implemented

- **Two-panel Studio workspace** — UI complete, but the right panel renders artifacts, not
  applications. Building state reflects LLM stages, not a real build.
- **Provider separation** — model-level only.
- **Error transparency** — typed codes exist; stage-level tracing for users does not.
- **Multi-environment safety** — staging guarded, production not, no IaC.
- **Studio conversation polish** — plain text only, no markdown or rich progress cards.
- **Educational coverage** — reading, lesson and mini-app render as JSON or simple lists;
  eight renderer types are "planned".
- **i18n** — English only despite earlier EN/FA work noted in the roadmap doc.

## 18. Features not implemented

- Real React/TypeScript source-file generation, multi-file projects, file-editing agent tools.
- Builder service, isolated build execution, dependency allowlist, `tsc`/Vite builds, tests.
- Separate-origin preview, sandboxed iframe, signed preview URLs, CSP on previews.
- Object storage, persistent disks, preview hosting domain.
- Durable job queue or separate worker process; Redis in production.
- App versions (file-set snapshots), restore for apps, publishing built apps.
- Code tab / file viewer (Phase 9A says normal users should not see source; the doc also
  proposes a read-only Code tab — a product decision to settle before 9C).
- Egress control for build workers; classifier-based moderation.
- Hermes Agent integration (does not exist; NOT APPLICABLE unless reintroduced by decision).

---

## 19. Risks to existing functionality

1. **A push to the feature branch deploys to production (HIGH, VERIFIED).** Service `ASSET`
   has `autoDeploy=yes` on `feature/ai-studio-projects-foundation`. The branch currently
   differs from production by the Phase 8H fixes and the never-CI-tested Phase 9B UI.
2. **Production runs a commit whose API tests fail on Postgres (HIGH, VERIFIED).** Live
   commit `524724f` failed CI's API job; the fixes are on staging, not production.
3. **Environments track different branches (HIGH, VERIFIED).** `master` (staging) and the
   feature branch (production) have diverged in both directions. There is no branch
   protection and no PR open.
4. **Staging database expires 2027-01-14 (HIGH, VERIFIED).** Free Render Postgres, under a
   month away. Staging data and the staging acceptance environment disappear unless the
   database is upgraded or recreated.
5. **Shared container.** Builder traffic must not land in this container; the trusted API
   currently holds DB and AI credentials alongside the public web server.
6. **Additive migrations are safe only if enforced.** Any builder migration must keep
   `kind='artifact'` defaults and pass `alembic check`.
7. **Artifact renderer removal.** Existing projects, versions and published content depend
   on it; it must remain until app projects are proven and migrated.
8. **Free-plan services on both environments.** Production already sleeps through about 30%
   of keep-alive pings; a builder on the same plan would be slower still.
9. **No backup evidence.** Neon backup/restore is an open question in
   `docs/REPOSITORY_INVENTORY.md`; the production database could not be inspected.
10. **Local test environment is not representative** (library and database differences).

### 19.5 Access still missing

- Production database metadata (Neon plan, storage, compute, backup policy) — read-only.
- Confirmation of whether an "ASSET-1" service exists outside this Render workspace.
- Dashboard confirmation of the staging database's network exposure (§11.1).

---

## 20. Recommended engineering priorities

**P0 — before any builder work (each needs an owner decision; none was changed)**

1. Decide the deployment model: turn off auto-deploy on production, or repoint production to
   `master`, so that pushes never reach production unattended.
2. Reconcile the branches (`master` ↔ feature branch) through a PR so CI runs on the combined
   history, then promote the Phase 8H fixes to production deliberately.
3. Deal with the staging database expiry before 2027-01-14 (upgrade or plan a rebuild).
4. Add a production identity guard before boot-time migrations (mirror `staging_guard.py`).
5. Rotate the credentials shared during onboarding.

**P1 — Phase 9B-0 assessment**

6. Execute the infrastructure readiness assessment: compare existing Render, Render plus an
   external isolated builder, and dedicated sandbox infrastructure; cover egress control,
   isolation, storage, preview origin, queueing, concurrency, cost and the threat model.
   §11 now supplies the baseline (two free web services, one expiring free database, no
   disks, no object storage, no workers).
7. Verify cold-start and build-latency behaviour empirically; the keep-alive failure rate is
   already evidence that free-plan instances sleep.

**P2 — hardening that the builder depends on**

8. Real provider configuration separation (per-purpose key/endpoint) if the owner wants Studio
   isolation from Companion.
9. Dependency audit and upgrade of the auth/JWT stack.
10. Security headers and CSP on the main app (prerequisite for a separate preview origin).
11. Repair or disable the `self-improve` cron, which has never succeeded.

**P3 — builder foundation (after 9B-0 is approved)**

12. Additive schema (`kind`, app versions, file blobs) with reversible migration.
13. Builder service skeleton with no secrets; template; artifact store abstraction.
14. Preview origin with sandbox and CSP; then the agent create-flow.

---

## 21. Gap matrix and recommended milestones (Studio transformation)

### 21.1 Reuse matrix — what the builder inherits unchanged

Reuse-first verdict: **the entire platform substrate carries over; nothing existing needs to
be rewritten for the builder.** Phase 9A's additive design (§2.3 of that document) is
confirmed by this audit.

| Existing asset | Reuse for the builder | Status |
|---|---|---|
| Durable job substrate: `StudioJob`/`StudioJobEvent`, leases, heartbeats, `recover_jobs`, `_reconcile_before_execution`, one-active-job constraint | Execution substrate for `app_create`/`app_edit` jobs; new event types only | VERIFIED reusable (`studio_job_service.py`) |
| SSE stack: `_job_stream_response`, `Last-Event-ID` resume, client `streamRequest` + `recoverFromJob`, idempotency keys | Identical protocol; `preview_ready` already exists as an event | VERIFIED reusable |
| `RequirementState` (merge, clarification policy, fingerprint, `decide_action`) | Agent requirement memory; extend with an app-spec section | VERIFIED reusable |
| LLM layer: `complete_json`, backoff, `Retry-After`, failover, `provider_error_code`, `TurnControl` | Provider transport for the builder agent | VERIFIED reusable |
| Moderation, false-success guards, `safe_rollback`, typed error taxonomy | Applied to sources and build reports | VERIFIED reusable |
| Ownership: `_project_or_404`, `reject_studio_session`, FK-safe deletion, row locking | Same discipline for app projects and file endpoints | VERIFIED reusable |
| Version/restore semantics (`ContentModuleVersion`, restore-appends) | Pattern for `studio_app_versions` | VERIFIED reusable (pattern) |
| Phase 9B two-panel UI (`StudioWorkspace`, `AppEnvironment`, `previewState`) | Left panel unchanged; right panel gains an iframe mode behind the existing `PreviewState` union (comments in `previewState.ts` already anticipate it) | VERIFIED reusable |
| Publishing/snapshot pattern (`publication_snapshot.py`, share tokens) | Pattern for publishing built bundles | PARTIAL (pattern reusable; app publishing not designed yet) |
| CI, Docker image patterns, staging guard | New builder service plugs into the same jobs | VERIFIED reusable |

### 21.2 Gap matrix (prioritized per the brief)

| # | Gap | Priority | Status | Root cause / evidence |
|---|---|---|---|---|
| 1 | Studio generation reliability in production | 1 | PARTIAL | Fixes exist and are CI-green on staging; production runs `524724f` which fails the revision-version test (§13.A). Cause: branch/deploy topology, not code. |
| 2 | Project/conversation isolation and persistence | 2 | VERIFIED working | `reject_studio_session`, `_project_or_404`, durable jobs, reconnect all pass tests. No known gaps. |
| 3 | Agent Core engineering capabilities (file tools, build, test) | 3 | UNRESOLVED | Agent is a JSON emitter; no tool-calling, no file surface, no exec anywhere in the API (§7, §9.3). Phase 9A §5.7 designs the tool set. |
| 4 | Secure Builder execution and network isolation | 4 | UNRESOLVED | No builder service exists. Render free plan has no egress firewall (Phase 9A R3/T3); current workspace has no worker or disk capacity (§11.1). |
| 5 | Source/version storage and preview hosting | 5 | UNRESOLVED | No object storage, no disks, no separate origin, no CSP (§11.1, S2). `artifact_key` abstraction from Phase 9A makes storage a later swap. |
| 6 | UI redesign and educational expansion | 6 | PARTIAL | Two-panel workspace done (`cd26eef`); preview is artifact-only. Eight renderer families "planned" in `contracts.py`. |

### 21.3 Recommended milestones

Milestone order extends Phase 9A §9 and preserves its exit gates; nothing here starts before
the P0 deployment decisions (§20) are made.

| Milestone | Scope | Gate |
|---|---|---|
| **M0.1 — Deployment repair (owner decision required)** | Turn off production auto-deploy (or repoint to `master`); reconcile branches via PR so CI covers the combined history; promote 8H fixes to production deliberately; production migration identity guard; staging-DB expiry decision | Production runs a CI-green commit; pushes can never deploy unattended |
| **M0.2 = Phase 9B-0** | Infrastructure readiness assessment: builder hosting options (existing Render vs Render+external builder vs dedicated sandbox), egress, storage, preview origin, queueing, concurrency, cost, threat model | Written assessment with a recommendation; no implementation |
| **M1 = Phase 9B** | Builder service skeleton (no secrets), template, additive migration (`kind`, app versions, file blobs), artifact store abstraction, signed preview serving | §7.2 #3 of Phase 9A on staging |
| **M2 = Phase 9C** | Builder agent create-flow, edu context, read-only Code tab, sandboxed iframe preview | §7.2 #1–#4 |
| **M3 = Phase 9D** | Conversational edits (`apply_patch`), repair loop, failure drills | §7.2 #5, #8 |
| **M4 = Phase 9E** | Versions/restore parity, publish for apps, GC | §7.2 #6–#7, #9 |
| **M5 = Phase 9F** | Hardening: egress policy, classifier moderation, cold-start/caching, editor | Production-readiness review |

---

## Appendix — Discrepancies between historical reports and the code

| Claim (source) | Code says |
|---|---|
| "Existing Agent Core based on the Hermes Agent framework" (brief) | In-house `app/agents/`; no Hermes code |
| "Three logical providers via settings" (Phase 9A §2.2) | One key/endpoint/client; model names differ |
| "Phase 8G report described structured error classification" (brief) | No 8G-labelled commit or doc; classification landed in 8H commits |
| "8 playable-game specs" (Phase 9A §3.2) | 11 entries in `PLAYABLE_GAME_SPECS` |
| "Phase 9B" (commit `cd26eef`) | UI shell only; Phase 9A defines 9B as the builder skeleton |
| EN/FA i18n (roadmap doc Phase 7A) | `lib/i18n/config.ts` is English-only |
| `apps/web/Dockerfile` node 20 vs root `Dockerfile` node 22 | Both present; CI uses 20 |
