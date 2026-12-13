# ASSET — Architecture Map (Stage 2)

**Scope:** the `apps/web` Next.js frontend and `apps/api` FastAPI backend, plus their database, AI, and deployment integrations.
**Method:** every claim below is grounded in source that was read during this review. Where behaviour was executed (route enumeration, OpenAPI generation, module import), it is called out explicitly.
**Constraint honoured:** no source or configuration was modified for this stage. This document is an added artefact only.

### Evidence legend

| Label | Meaning |
|---|---|
| **Confirmed (read)** | Directly verified by reading the cited implementation. |
| **Confirmed (runtime)** | Reproduced by executing the code (route dump, import, ASGI request, OpenAPI). |
| **Inferred** | A deduction from code shape or configuration; not directly executed. |

> **Important distinction.** This document describes the system that exists, not the system the filenames suggest. Several modules are named after capabilities they do not actually implement (`video_service`, `evals_service` judge, version "restore"), and several API surfaces are broader than the UI that consumes them.

---

## 1. High-level system architecture

ASSET is a **modular monolith** with two deployable units:

- `apps/web` — a Next.js 16 App Router frontend, almost entirely client-rendered (`'use client'`), with a same-origin `/api/*` rewrite to the backend (`apps/web/next.config.ts`).
- `apps/api` — a FastAPI application exposing `/api/v1`, plus `/health` and `/health/ready` (`apps/api/app/main.py:81-145`).

There is **no separate worker process**. Long-running content generation runs in **daemon threads inside the API process**, with job state persisted to the database and mirrored in an in-process cache (`apps/api/app/services/content_jobs_service.py:12-14, 47-62`). This is the single most consequential architectural decision in the system: it explains both the restart-recovery logic and the multi-worker limitations.

```mermaid
flowchart LR
  B["Browser"] -->|"HTTPS"| W["Next.js web app<br/>apps/web"]
  W -->|"/api/:path* rewrite"| A["FastAPI API<br/>apps/api"]
  A -->|"SQLAlchemy"| D[("PostgreSQL prod<br/>SQLite dev")]
  A -->|"OpenAI-compatible HTTPS"| L["LLM provider<br/>NVIDIA / OpenAI"]
  A -.->|"optional"| R[("Redis<br/>cache + rate limit")]
  A -->|"curated URLs"| C["LibriVox / archive.org<br/>audio"]
  A -.->|"legacy path"| Y["YouTube embeds"]
  W -->|"static assets"| S["Next.js standalone server"]
```

| Concern | Implementation | Evidence |
|---|---|---|
| Frontend server | Next.js standalone output | `apps/web/next.config.ts` |
| API proxy | `/api/:path*` → `API_BASE_URL` (default `http://127.0.0.1:8000`) | `apps/web/next.config.ts` |
| API entry | `create_app()` + module-level `app` | `apps/api/app/main.py:81-145` |
| Data store | SQLAlchemy 2.x; SQLite or PostgreSQL via `DATABASE_URL` | `apps/api/app/db/session.py:22-39` |
| Durable work | `ContentJob` rows + daemon threads | `apps/api/app/services/content_jobs_service.py` |
| AI | OpenAI-compatible chat completions over `httpx` | `apps/api/app/agents/llm.py:179-241` |
| Auth | JWT access token + httpOnly refresh cookie | `apps/api/app/core/security.py`, `auth_service.py` |
| Deployment | Render (API + web), custom domain `assetaihub.ir` | `README.md`, `next.config.ts` redirect |

### Architectural style

- **Layered monolith:** routers → services/agents → models.
- **Feature-oriented routers**, **capability-oriented services**; no domain module boundaries or dependency-injection container.
- **Synchronous SQLAlchemy sessions** in both request handlers and background threads.
- **Chat is a first-class subsystem**, not a thin UI over content: it has its own streaming pipeline, persistence model, quiz/lesson-plan rich messages, and memory.

### Main runtime processes

1. **HTTP request path:** Next.js page → `lib/api.ts` `request()` → `/api/v1/...` → FastAPI router → service/agent → SQLAlchemy → JSON.
2. **Streaming chat path:** browser `fetch` + `ReadableStream` → `POST /chat/stream` → `StreamingResponse` (SSE) → `orchestrator` → provider stream.
3. **Background generation path:** `POST /content/generate/batch` → `ContentJob` row + daemon thread → `orchestrator.build_module` → `ContentModule` + versions → poll endpoint.

---

## 2. Frontend component architecture

### 2.1 Route inventory

All pages are under `apps/web/app`. Most route pages are client components (`'use client'`); `/about`, `/privacy`, and `/terms` are server components that import `LegalShell`.

| Route | File | Role / notes |
|---|---|---|
| `/` | `app/page.tsx` (1350 lines) | Marketing landing; `'use client'` |
| `/login` | `app/login/page.tsx` | Credentials login |
| `/signup` | `app/signup/page.tsx` | Registration + role/level selection |
| `/dashboard` | `app/dashboard/page.tsx` (780 lines) | Learner/teacher hub; tab container |
| `/teacher-studio` | `app/teacher-studio/page.tsx` (697 lines) | Agent Studio content pipeline |
| `/classroom` | `app/classroom/page.tsx` | Classes, assignments, analytics |
| `/improvements` | `app/improvements/page.tsx` | Agent improvement proposals/policies |
| `/admin` | `app/admin/page.tsx` | Admin console |
| `/proficiency-test` | `app/proficiency-test/page.tsx` | Level placement test |
| `/public/activities/[token]` | `app/public/activities/[token]/page.tsx` | Anonymous share + authenticated assessment |
| `/about`, `/privacy`, `/terms` | corresponding `page.tsx` | Legal/marketing |

**Confirmed (read):** `apps/web/app/**/page.tsx`.

### 2.2 Layouts and shell

- `app/layout.tsx` provides the global HTML shell, `Inter` font, metadata, the pre-render theme init script, and wraps children in `ThemeProvider` + `I18nProvider` (`app/layout.tsx:5-36`).
- `components/layout/AppShell.tsx` is the signed-in chrome for non-dashboard pages: brand, role-filtered nav, theme toggle, account chip, logout.
  - Nav items and role gates: `AppShell.tsx:23-34` (`hub` all roles; `studio`, `classroom`, `improvements` teacher/admin; `admin` admin only).
  - Role is read from `localStorage` via `getUser()` (`AppShell.tsx:56-63`), so the shell renders optimistically and is **not** an authorization boundary.
- The dashboard does **not** use `AppShell`; it composes its own `Sidebar`, `TopBar`, and tab components (`components/dashboard/*`).

### 2.3 Authentication flow (frontend)

- `lib/auth.ts` stores only the short-lived **access token** and user profile in `localStorage` (`TOKENS_KEY`, `USER_KEY`, `AUTH_COOKIE` at `lib/auth.ts:32-34`).
- The refresh token is **never** in JS-readable storage; it is an httpOnly cookie set by the API (`apps/api/app/services/auth_service.py:77-92`).
- A non-httpOnly `asset_auth=1` marker cookie is used only for optimistic route gating.
- `proxy.ts` (Next.js 16 proxy, formerly middleware) redirects unauthenticated users away from `/dashboard` and `/teacher-studio`, and authenticated users away from `/login` and `/signup` (`proxy.ts:12-40`).
  - **Note:** the matcher does **not** include `/classroom`, `/improvements`, or `/admin` (`proxy.ts:38-40`); those pages rely on API 403s and client-side role checks.

### 2.4 State management

There is **no Redux, Zustand, Jotai, or React Query**. State is:

- **Local component state** (`useState`/`useEffect`) for pages, forms, loading, errors, and results.
- **`localStorage`** for session tokens/profile (`lib/auth.ts`).
- **A tiny external store** for the dashboard sidebar collapse state (`useSyncExternalStore` in `app/dashboard/page.tsx:93-100`).
- **Server state is re-fetched manually** after mutations (e.g. `api.content.get(result.id)` after edit/publish).
- **Polling** instead of push for generation progress (`teacher-studio/page.tsx:220-241`).

Consequences: simple and dependency-free, but every page re-implements loading/error/refresh logic, and there is no shared cache or request deduplication.

### 2.5 API client and request handling

`apps/web/lib/api.ts` (1250 lines) is the single client.

- Base path is the relative constant `API = "/api/v1"` (`lib/api.ts:762`), proxied by Next.
- `request<T>()` (`lib/api.ts:122-175`):
  - Adds `Authorization: Bearer <access_token>` when `auth !== false`.
  - Sends JSON and `cache: "no-store"`.
  - On `401`, calls `refreshExpiredSession()` once and retries the original request; concurrent 401s share one in-flight refresh (`refreshInFlight`, `lib/api.ts:68`, `140-150`).
  - Parses JSON or text; throws `ApiError(status, message, code)` with `describeError()` normalising FastAPI validation arrays (`lib/api.ts:73-120`).
  - On refresh failure: clears session and redirects to `/login`.
- `streamRequest()` (`lib/api.ts:775+`) implements SSE over `fetch` (because `EventSource` cannot POST or set headers):
  - 35 s silence watchdog, 8 min total deadline.
  - Treats a stream that ends without `done`/`error` as an error, not success.
- Domain methods are grouped object literals: `auth`, `users`, `chat`, `content`, `progress`, `classroom`, `admin`, `agents`, etc.
- Types are **hand-written mirrors** of backend Pydantic schemas (`ContentModule` at `lib/api.ts:327-345`, `PublicQuiz`, `AssessmentResult`, …). This is a deliberate no-codegen choice and a drift risk (see §10).

### 2.6 Teacher Studio

`app/teacher-studio/page.tsx` is the most feature-dense page.

| Flow | Handler | API calls |
|---|---|---|
| Requirements analysis | `handleAnalyze` (`:103-117`) | `api.content.analyzeRequirements` |
| Clarification round | `handleSubmitAnswers` (`:119-132`) | same, with `previous_brief` + `answers` |
| Approve → generate | `handleApprove` (`:134-139`) | `handleGenerate` with brief overrides |
| Manual generation | `handleGenerate` (`:170-255`) | `generateBatchStart` → poll `generateBatchStatusLight` every 2 s → `get(module_id)` |
| Legacy fallback | same (`:193-200`) | synchronous `api.content.generate` on 404 |
| Edit preview | `handleEditPreview` (`:141-152`) | `editPreview` |
| Edit apply | `handleEditApply` (`:154-168`) | `editApply` then `get` |
| Version history / restore | inline at `:640-647` | `listVersions`, `restoreVersion`, `listVersions` |
| Publish / republish | `handlePublish` (`:257-268`), inline `:658` | `setStatus('published')`, `getShare`, `get` |
| Unpublish | inline `:659` | `unpublish`, `get` |

**Observed behaviour:**
- The generation loop has an 8-minute deadline and maps backend stages to teacher-readable labels (`:206-241`).
- A job status is treated as terminal only for `done` and `error` (`:232-240`).
- The "Unpublished changes available" indicator reads `result.published_version_id` and `result.current_version_id` (`:655`), but `ModuleOut` does not return those fields (see §10, D6).
- The format selector offers `video` (`:344`), although the backend video path is currently broken (see §10, D3).

### 2.7 Public activity page

`app/public/activities/[token]/page.tsx` (94 lines):

- Fetches `api.content.publicActivity(token)` on mount (`:19-24`).
- Renders title/level/body and `ArtifactRenderer` (`:56-61`).
- `isAssessment` is true for `quiz` **or** `exam` (`:26`).
- Reads questions only from `data.artifact.questions` (`:27`).
- "Start assessment" requires authentication; otherwise redirects to `/login?next=...` (`:29-37`).
- Submits `{question_id, answer}` pairs to `api.content.submitAssessment` (`:39-51`).
- Shows only `score` in the result card (`:86-91`).

**Mismatch:** exam artifacts store questions under `artifact.sections[*].questions` (`app/schemas/artifact.py:57-67`), not `artifact.questions`; the public page will show an empty question list for exams even though the backend can grade them.

### 2.8 ArtifactRenderer and child renderers

`components/studio/ArtifactRenderer.tsx` (115 lines) is the only typed-artifact renderer.

| Artifact type | Renderer | Behaviour |
|---|---|---|
| `flashcard` | `Flashcards` (`:6-24`) | Front/back flip, prev/next |
| `game` | `Game` (`:26-60`) | Client-side answer check, exposes `r.answer` on wrong answer |
| `quiz` | inline (`:70-84`) | Displays question + options only |
| `exam` | inline (`:85-97`) | Displays sections + questions only |
| `mini_app` | inline (`:98-114`) | Title, instructions, vocabulary, raw JSON `visual` |

**Confirmed:** the game renderer performs correctness checking in the browser using the `answer` field (`:42-44`). This is appropriate for a game but means game answers are intentionally shipped to the client.

### 2.9 Shared components

- `components/ui/*` — design-system primitives: `Button`, `Card`, `Field`, `Badge`, `Avatar`, `ProgressBar`, `Ring`, `Segmented`, `Spinner`, `Skeleton`, `EmptyState`, `PageHeader`, `SectionHeading`.
- `components/auth/*` — `AuthShell`, `RolePicker`.
- `components/dashboard/*` — `Sidebar`, `TopBar`, `HubTab`, `CompanionTab` (1193 lines), `LibraryTab`, `ProgressTab`, `ProfileTab`, `SettingsTab`, `PracticeModal`, `McqCard`, `ListeningLab`, `MiniAppChart`.
- `components/studio/ArtifactRenderer.tsx` — shared by Teacher Studio and the public activity page.
- `components/LessonPlanCard.tsx`, `WordOrderGame.tsx` — rich chat artefacts.
- `components/legal/*` — legal page chrome/TOC.

```mermaid
flowchart TD
  L["app/layout.tsx"] --> P["Route page"]
  P --> SH["AppShell<br/>(non-dashboard)"]
  P --> DB["Dashboard shell<br/>Sidebar + TopBar"]
  DB --> T1["HubTab"]
  DB --> T2["CompanionTab"]
  DB --> T3["LibraryTab"]
  DB --> T4["ProgressTab"]
  DB --> T5["ProfileTab"]
  DB --> T6["SettingsTab"]
  T3 --> PM["PracticeModal"]
  T2 --> MC["McqCard"]
  T2 --> LP["LessonPlanCard"]
  T2 --> WG["WordOrderGame"]
  TS["teacher-studio"] --> AR["ArtifactRenderer"]
  PA["public/activities/[token]"] --> AR
  T1 --> UI["components/ui/*"]
  SH --> UI
```

### 2.10 Error and loading-state handling

- **Errors:** page-local `error` string, rendered as text/`Alert`; `ApiError` surfaces backend `detail`; network errors fall back to generic messages.
- **Loading:** `loading` booleans, `Spinner`, `Skeleton`, disabled buttons, "Analyzing…"/"Submitting…" labels.
- **Streaming:** explicit status/delta events, heartbeats, silence and total deadlines (`lib/api.ts:764-854`).
- **Polling:** 2 s interval, 8 min deadline, no exponential backoff (`teacher-studio/page.tsx:220-241`).
- **No global error boundary or toast system** was found; errors are per-page and can be overwritten.

---

## 3. Backend service architecture

### 3.1 Application factory and lifecycle

`apps/api/app/main.py`:

- `create_app()` at `:81-142`; module-level `app = create_app()` at `:145`.
- **Lifespan** (`:28-46`):
  - On SQLite, `Base.metadata.create_all()` (`:31-32`) — dev convenience.
  - `_ensure_sqlite_columns()` (`:33`, `:49-78`) adds a hardcoded set of columns via raw `ALTER TABLE`.
  - Restart recovery: any `ContentJob.status == "running"` becomes `"failed"` (`:39-43`).
- **Middleware** (`:91-98`): `RequestContextMiddleware` (request id + access log) and `CORSMiddleware` from `settings.cors_origins`.
- **Routers:** `app.include_router(api_router, prefix=settings.api_v1_prefix)` (`:100`).
- **Health:** `/health` returns status/version/environment/database/agent-configured; `/health/ready` checks `SELECT 1` (`:102-126`).
- **Error mapping:** `AgentNotConfigured` → 503; `AgentError` → 502 (`:134-140`).

### 3.2 Router aggregation

`apps/api/app/api/v1/router.py:5-32` includes 12 routers: auth, users, chat, agents, content, quiz, classroom, progress, listening, iteration, feedback, admin.

### 3.3 Service inventory (27 modules)

| Service | Size | Responsibility |
|---|---:|---|
| `account_service.py` | 331 | Profile export/delete, cascade cleanup |
| `adaptive.py` | 48 | Level change policy |
| `admin_service.py` | 226 | Admin stats, users, modules, audit, export |
| `assessment_service.py` | 76 | Published-version assessment start/submit/get |
| `audit.py` | 46 | Audit log writes |
| `auth_service.py` | 114 | Registration, login, JWT issue/refresh, cookie |
| `chat_service.py` | 284 | Session listing, history, message persistence, prompt context |
| `classroom_service.py` | 424 | Classes, enrollment, assignments, analytics |
| `content_jobs_service.py` | 183 | Background generation job lifecycle |
| `content_service.py` | 173 | Content module persistence/serialization/publish state |
| `edit_service.py` | 49 | LLM edit preview/apply + version creation |
| `evals_service.py` | 447 | Eval cases/runs/summary (LLM judge is dead; see §10) |
| `feedback_service.py` | 94 | Learner feedback |
| `grading.py` | 210 | Answer normalization/matching |
| `improvement_service.py` | 347 | Agent improvement proposals/policies |
| `iteration_service.py` | 336 | Prompt/policy versioning and experiments |
| `listening_service.py` | 554 | Curated audio catalog + comprehension questions |
| `memory_service.py` | 245 | Learner/agent memory |
| `observability.py` | 123 | Agent run records, daily ceiling |
| `proficiency_service.py` | 86 | Placement test generation/scoring |
| `progress_service.py` | 378 | Attempts, mastery, XP, stats |
| `publishing_service.py` | 42 | Publish/unpublish, share token |
| `quiz_service.py` | 244 | Server-side practice/module grading |
| `research_service.py` | 216 | Research dataset export |
| `retention.py` | 47 | Data retention purge |
| `version_service.py` | 35 | Immutable artifact versions/restore |
| `video_service.py` | 343 | **Broken at import** (literal `PY`); see §10 |

### 3.4 Agent modules

`apps/api/app/agents/`:

| Module | Responsibility |
|---|---|
| `providers.py` | Configuration check, `AgentError`/`AgentNotConfigured` |
| `llm.py` | Client, `complete`, `complete_json`, streaming, failover, JSON extraction |
| `planner.py` | `plan`, `analyze_requirements`, deterministic brief fallback |
| `generator.py` | Artifact/question generation from plan |
| `verifier.py` | Deterministic checks + optional LLM review |
| `orchestrator.py` | Tutor turns, streaming, image turns, `build_module` pipeline |
| `judge.py` | Word-order adjudication |
| `moderation.py` | Denylist screening |
| `skills.py` | Skill definitions/lookup |

### 3.5 Layering and transaction boundaries

```mermaid
flowchart TB
  R["FastAPI routers<br/>app/api/v1/routers/*"] --> S["Services<br/>app/services/*"]
  R --> A["Agents<br/>app/agents/*"]
  A --> S
  S --> M["SQLAlchemy models<br/>app/models/*"]
  S --> DB[("DB session<br/>app/db/session.py")]
  A --> LLM["LLM provider<br/>httpx"]
  S --> OBS["observability<br/>agent_runs"]
```

- Routers are thin; most business logic is in services.
- **Services commit** rather than routers (e.g. `content_service.create_module` `db.commit()` at `:106`; `version_service.create_version` at `:21`; `publishing_service` at `:29`).
- Several services use `flush()` then `commit()`; routers occasionally re-query/`refresh()` after a service call (e.g. `restore_version` in `content.py:309-310`).
- **Acknowledgement of mixed transaction ownership:** this makes multi-step operations non-atomic across service calls and complicates retries.

### 3.6 Main architectural observations

1. **No repository layer** — services query SQLAlchemy directly; models are the shared contract.
2. **God services** — `listening_service` (554), `evals_service` (447), `classroom_service` (424), `progress_service` (378), `improvement_service` (347), `iteration_service` (336), `account_service` (331) combine several concerns.
3. **Duplicated artifact validation** — `verifier.py:166-172` and `content_jobs_service.py:137-144` both check artifact type, with different error handling.
4. **Two grading paths** — `quiz_service` (server-side, answer-key safe) and `assessment_service` (published-version, server-side) are separate implementations for similar concepts.
5. **Status vocabularies are not unified** (see §10, D10).

---

## 4. API routing architecture

### 4.1 Prefix map

`api_router` is mounted at `settings.api_v1_prefix` (`/api/v1`, `config.py:65`). Router prefixes:

| Router | Prefix | Auth baseline |
|---|---|---|
| `auth` | `/auth` | Public (login/signup/refresh); `/me` authenticated |
| `users` | `/users` | Authenticated |
| `chat` | `/chat` | Authenticated |
| `agents` | `/agents` | Authenticated (role checks inside) |
| `content` | `/content` | Mixed: teacher role for authoring; authenticated for reads/assessment; public token endpoint |
| `quiz` | `/quiz` | learner/teacher/admin |
| `classroom` (`classes`) | `/classes` | Authenticated; teacher ownership for mutations |
| `progress` | `/progress` | Authenticated |
| `listening` | `/listening` | Authenticated |
| `iteration` | `/iteration` | teacher/admin |
| `feedback` | `/feedback` | Authenticated (summary teacher/admin) |
| `admin` | `/admin` | admin |

**Confirmed (runtime):** 91 routes are registered (including `/`, `/health`, `/health/ready`, `/docs`, `/openapi.json`, `/redoc`).

### 4.2 Content router ordering

Declared order in `content.py`:

1. `POST /generate/batch`
2. `GET /generate/batch/{job_id}`
3. `GET /generate/batch/{job_id}/status`
4. `POST /generate`
5. `POST /requirements/analyze`
6. `POST /{module_id}/edit/preview`
7. `POST /{module_id}/edit/apply`
8. `GET /{module_id}/versions`
9. `POST /{module_id}/versions/{version_number}/restore`
10. `POST /{module_id}/publish`
11. `POST /{module_id}/unpublish`
12. `GET /{module_id}/share`
13. `GET /public/activities/{token}`
14. `POST /public/activities/{token}/attempts`
15. `POST /assessment-attempts/{attempt_id}/submit`
16. `GET /assessment-attempts/{attempt_id}`
17. `GET ""`
18. `GET /{module_id}`
19. `POST /{module_id}/status`

Static segments (`public`, `assessment-attempts`, `requirements`, `generate`) are declared before the catch-all `/{module_id}` where it matters, so no collision was found. **However**, `GET /{module_id}` is declared *after* `GET /{module_id}/versions`, which is correct; and `GET /public/...` before `GET /{module_id}` is safe because the paths have different segment counts.

**Inferred risk:** any future static route added *after* `GET /{module_id}` with a single segment (e.g. `/content/library`) would be shadowed by `/{module_id}` and fail with a 422 (invalid int).

### 4.3 OpenAPI and docs are broken

`GET /public/activities/{token}` is declared as:

```python
def public_activity(token: str, db: Session = Depends(get_db), response: Response = None):
```

but `Response` is **not imported** in `content.py` (imports at `:6` are `APIRouter, Depends, HTTPException, status`). With `from __future__ import annotations`, the annotation remains a forward reference.

**Confirmed (runtime):**
- `app.openapi()` raises `PydanticUserError` (`ForwardRef('Response')` is not fully defined).
- `GET /openapi.json` returns **500**.
- The route's dependency graph contains a **query parameter named `response`** of type `ForwardRef('Response')` with default `None`.

**Consequences:**
1. `/docs` and `/redoc` cannot render.
2. `response is not None` is effectively always false for normal requests, so the intended `Cache-Control: no-store` header (`content.py:379-380`) is **never set**.
3. A client that sends `?response=...` would reach the header branch with a string, causing an `AttributeError` → 500.

### 4.4 Error conventions

| Condition | Status | Path |
|---|---|---|
| Missing/expired access token | 401 | `deps.py:27-58` |
| Wrong role | 403 | `deps.py:61-72` |
| Resource not found | 404 | routers/services |
| Validation conflict | 409 | `content.py:283-284` |
| Ownership failure on edit apply | 403 | `content.py:285-286` |
| Publish domain error | 400 | `content.py:319-320` |
| Agent unconfigured | 503 | `main.py:134-136` |
| Agent provider failure | 502 | `main.py:138-140` |
| Daily AI ceiling | 429 | `observability.py:42-51` |
| Moderation rejection | 400/422 | `content.py:64-66, 208-213` |

Inconsistency: edit preview maps both `ValueError` and `PermissionError` to **404** (`content.py:269-270`), while edit apply maps them to 409/403. A permission failure during preview is therefore indistinguishable from "not found".

---

## 5. Main component dependency map

### 5.1 Cross-stack dependency graph

```mermaid
flowchart LR
  subgraph FE["apps/web"]
    PAGE["Route page"]
    COMP["Shared component"]
    API["lib/api.ts"]
    AUTH["lib/auth.ts"]
    PROXY["proxy.ts"]
  end
  subgraph BE["apps/api"]
    ROUTER["Router"]
    SVC["Service"]
    AGENT["Agent"]
    MODEL["Model"]
  end
  DB[("Database")]
  LLM["LLM provider"]

  PROXY --> PAGE
  PAGE --> COMP
  PAGE --> API
  PAGE --> AUTH
  API --> ROUTER
  ROUTER --> SVC
  ROUTER --> AGENT
  AGENT --> SVC
  SVC --> MODEL
  MODEL --> DB
  AGENT --> LLM
```

### 5.2 Authentication path

1. `app/login/page.tsx` → `api.auth.login()` → `POST /api/v1/auth/login`.
2. `auth.py:30-52` → `auth_service.authenticate()` (bcrypt) → `issue_credentials()` → sets httpOnly refresh cookie, returns access token.
3. `lib/auth.ts` stores access token + user in `localStorage` and sets `asset_auth=1`.
4. Subsequent `request()` calls attach `Authorization: Bearer`.
5. On 401, `refreshExpiredSession()` → `POST /auth/refresh` (cookie) → retry once.
6. `proxy.ts` gates `/dashboard` and `/teacher-studio` using `asset_auth`.

### 5.3 Chat tutor path (streaming)

```mermaid
sequenceDiagram
  participant U as Learner UI
  participant API as FastAPI /chat/stream
  participant CS as chat_service
  participant O as orchestrator
  participant L as LLM
  participant DB as DB

  U->>API: POST /chat/stream (text, session_id)
  API->>CS: add_message(user)
  CS->>DB: INSERT chat_history
  API->>O: resolve skill / build prompt
  O->>L: stream chat completion
  L-->>O: token deltas
  O-->>API: deltas + final payload
  API-->>U: SSE status/delta/quiz/plan/done
  API->>CS: add_message(agent, kind/quiz/plan)
  CS->>DB: INSERT chat_history (+ attachments)
```

**Confirmed (read):** `chat.py:332-426` and `:427-626`; `chat_service.add_message` at `:105-144`; `orchestrator.tutor_turn` at `:302-419`.
**Inferred:** exact event names are backend-defined; the client dispatches `status`, `delta`, `quiz`, `plan`, `done`, `error` handlers (`lib/api.ts:775+`).

### 5.4 Teacher Studio generation path

```mermaid
sequenceDiagram
  participant T as Teacher UI
  participant API as /content
  participant J as content_jobs_service
  participant O as orchestrator
  participant DB as DB
  participant L as LLM

  T->>API: POST /requirements/analyze
  API-->>T: brief + clarification questions
  T->>API: POST /generate/batch
  API->>J: start_job()
  J->>DB: INSERT content_jobs (running)
  J->>O: build_module (daemon thread)
  loop plan → generate → verify
    O->>L: complete_json
  end
  O->>DB: create_module + version
  J->>DB: UPDATE content_jobs done
  T->>API: GET /generate/batch/{id}/status (2s)
  API-->>T: progress/stage
  T->>API: GET /content/{module_id}
  API-->>T: ModuleOut (teacher answers visible)
```

**Confirmed (read):** `content.py:42-231`; `content_jobs_service.py:47-183`; `orchestrator.build_module` at `:543-631`.

### 5.5 Editing and versioning path

1. `POST /content/{id}/edit/preview` → `edit_service.preview_edit` → LLM `complete_json` → proposed artifact (not persisted).
2. `POST /content/{id}/edit/apply` → `edit_service.apply_edit`:
   - ownership check (`edit_service.py:8-14`);
   - optimistic concurrency: `expected_version_id` must equal `module.current_version_id` (`:45-46`);
   - `version_service.create_version` writes a new row and updates `module.artifact_json` + `current_version_id` (`version_service.py:12-23`).
3. `GET /content/{id}/versions` → `list_versions`.
4. `POST /content/{id}/versions/{n}/restore` → `restore_version` creates a **new** version from the old artifact (`version_service.py:31-35`).

**Confirmed limitation:** only `artifact_json` is versioned. `body`, `title`, `summary`, `verification`, and `module_questions` are not in the snapshot model (`ContentModuleVersion` at `models/content_version.py:10-19`).

### 5.6 Publishing and public retrieval path

1. `POST /content/{id}/publish` → `publishing_service.publish`:
   - ownership check (`:8-9`);
   - pins `published_version_id = current_version_id` if present (`:10-17`);
   - sets `status = "published"`;
   - generates a `share_token` if missing (`:19-28`).
2. `POST /unpublish` sets `status="draft"`, clears `share_token` and `published_version_id` (`:33-42`).
3. `GET /content/public/activities/{token}`:
   - finds module by token; requires published + published version (`content.py:367-372`);
   - loads the version's artifact and sanitizes quiz/exam answers (`:373-378`, `_sanitize_artifact` at `:341-361`);
   - returns **current** `module.body`/`summary`, not the version's body (`:381-387`).

**Republish semantics (confirmed):** `publish` reuses an existing `share_token`; `unpublish` clears it, so unpublish → republish generates a new token and revokes the old link.

### 5.7 Assessment path

```mermaid
sequenceDiagram
  participant L as Learner UI
  participant API as /content/public
  participant AS as assessment_service
  participant DB as DB

  L->>API: GET /public/activities/{token}
  API-->>L: sanitized artifact (no answers)
  L->>API: POST /public/activities/{token}/attempts
  API->>AS: start_attempt()
  AS->>DB: INSERT assessment_attempts (published_version_id pinned)
  API-->>L: attempt_id
  L->>API: POST /assessment-attempts/{id}/submit
  API->>AS: submit_attempt()
  AS->>DB: load pinned version artifact, grade server-side
  AS->>DB: UPDATE attempt (score/result/status=graded)
  API-->>L: score + per-question results
```

**Confirmed (read):** `assessment_service.py:19-76`; `content.py:390-417`.

### 5.8 Learner library/practice path

- `GET /content` for a learner forces `status="published"` (`content.py:429-430`).
- `LibraryTab` lists modules; practice answers are graded by `quiz_service.grade_module` via `POST /quiz/modules/{question_id}/answer` (`quiz_service.py:211+`), which loads the question, checks the module is published, and records progress.
- **Confirmed:** the dashboard does **not** use `ArtifactRenderer`; no `artifact` references were found in `app/dashboard/page.tsx` or `components/dashboard/*`.

---

## 6. Database integration map

### 6.1 Engine and session

`apps/api/app/db/session.py`:

- `create_engine(settings.database_url, ...)`.
- SQLite: `connect_args={"check_same_thread": False}` (`:22-23`).
- PostgreSQL: pool size/overflow/recycle, `options="-c timezone=utc"` (`:24-31`).
- `SessionLocal = sessionmaker(autocommit=False, autoflush=False, ...)` (`:39`).
- `get_db()` yields a session and always closes it (`deps.py:19-24`).

**Confirmed:** SQLite does **not** enable `PRAGMA foreign_keys=ON`; FK `ondelete` behaviour is therefore not enforced in SQLite unless configured elsewhere (none found).

### 6.2 Model inventory

| Model | Table | Key fields / relationships |
|---|---|---|
| `User` | `users` | id, name, email, password_hash, role, level, level_locked, goals/interests |
| `ContentModule` | `content_modules` | id, title, type, level, body, summary, source_prompt, confidence, status, artifact_json, current_version_id, published_version_id, share_token, verification, created_by → users |
| `ModuleQuestion` | `module_questions` | id, module_id → content_modules, position, question, options (JSON), answer, explanation, skill |
| `ContentModuleVersion` | `content_module_versions` | id, module_id → content_modules (CASCADE), version_number, artifact_json, description, created_by, created_at; unique (module_id, version_number) |
| `ContentJob` | `content_jobs` | id (string), teacher_id → users, prompt, level, module_type, length, subject, status, progress, stage, module_id, error, timestamps |
| `AssessmentAttempt` | `assessment_attempts` | id, learner_id → users, module_id → content_modules, published_version_id → content_module_versions, status, score, answers_json, result_json, timestamps |
| `ChatHistory` | `chat_history` | id, learner_id → users, session_id, sender, text, kind, quiz_group/title/kind, plan_json, created_at |
| `ChatAttachment` | `chat_attachments` | id, message_id → chat_history (CASCADE), learner_id → users, name, mime, data, created_at |
| `Classroom` / `Enrollment` / `Assignment` | `classes`, `enrollments`, `assignments` | teacher_id, join_code, class_id, learner_id, module_id, due_at |
| `Attempt` / `SkillMastery` / `LearnerAgentMemory` / `AgentMemory` | progress tables | learner_id, skill, is_correct, counts, strategy/weakness |
| `PracticeQuestion` | `practice_questions` | learner_id, session_id, quiz_group, question/options/answer/skill |
| `AgentRun` | `agent_runs` | user_id, flow, step, agent, status, latency, tokens, billable |
| `AgentStep` / audit / iteration / feedback / research models | various | observability, audit, prompt/policy versions, feedback, exports |

**Confirmed (file list):** `app/models/*.py` (14 files; table names above).
**Inferred:** relationship cardinalities for classroom/progress tables are based on FK columns and service usage; not every relationship is declared on the ORM models.

### 6.3 ER diagram (core content path)

```mermaid
erDiagram
  USERS ||--o{ CONTENT_MODULES : creates
  USERS ||--o{ CONTENT_JOBS : starts
  USERS ||--o{ ASSESSMENT_ATTEMPTS : takes
  USERS ||--o{ CHAT_HISTORY : owns
  USERS ||--o{ CHAT_ATTACHMENTS : uploads

  CONTENT_MODULES ||--o{ MODULE_QUESTIONS : contains
  CONTENT_MODULES ||--o{ CONTENT_MODULE_VERSIONS : snapshots
  CONTENT_MODULES ||--o{ ASSESSMENT_ATTEMPTS : assessed_by

  CONTENT_MODULE_VERSIONS ||--o{ ASSESSMENT_ATTEMPTS : pins
  CHAT_HISTORY ||--o{ CHAT_ATTACHMENTS : has
  CONTENT_JOBS }o--|| CONTENT_MODULES : produces
```

### 6.4 Migrations

- Alembic chain is linear and reaches head `j6f7a8b9c0d1` (Stage 1 inventory).
- `alembic.ini` URL is a placeholder; `env.py` overrides from `settings.database_url` or `-x db_url`.
- Migrations use named FKs where SQLite batch mode requires it (`h4d5e6f7a8b9`, `i5e6f7a8b9c0`).
- **Dev/prod divergence:** SQLite startup runs `create_all` + raw `ALTER TABLE`; production relies on Alembic (`main.py:30-33`). A dev DB can therefore be schema-current without matching Alembic history (Stage 1 found the local `asset.db` stale/drifted).

### 6.5 Data access patterns

- `selectinload(ContentModule.questions)` avoids N+1 for module reads (`content_service.py:120, 133`).
- `chat_service.list_sessions` performs **one query per session** to find the first user message (`chat_service.py:26-46`) — N+1 by design.
- Services commit; routers usually do not. Cross-service operations (create module → create version) are **not atomic** because `create_module` commits before `create_version`, and version creation exceptions are swallowed (`content_service.py:106-113`).

---

## 7. AI integration map

### 7.1 Provider abstraction

`apps/api/app/agents/providers.py`:

- `is_configured()` gates generation (503 if no API key).
- `AgentError`, `AgentNotConfigured` map to 502/503 in `main.py`.

`apps/api/app/agents/llm.py`:

- OpenAI-compatible client (`httpx`); base URL/model from settings (`config.py:112-126`).
- `_chat_completions()` implements **model failover**: on "model not found", tries the next candidate; remembers the working model for the process (`llm.py:179-205`).
- `complete()` returns `(content, prompt_tokens, completion_tokens)`; wraps provider failures as `AgentError` (`:208-241`).
- `complete_json()` parses JSON, retries transient failures, and **retries unparseable output with `disable_thinking=True`** to work around reasoning models consuming the completion budget (`:244+`).
- `_message_content()` falls back to `reasoning_content` when `content` is empty (`:135-140`).
- `extract_json()` tolerates fenced JSON and prose before/after (`:112-132`).
- Thinking suppression is controlled by `settings.llm_extra_body()`: `ai_disable_thinking` is a global switch, and per-call `disable_thinking` forces it off (`config.py:236-265`).

### 7.2 Agent roles

| Agent | Entry | Output |
|---|---|---|
| Planner | `planner.plan` | `ModulePlan` (title, objectives, question count, skills) |
| Requirements | `planner.analyze_requirements` | `GenerationBrief` + clarification questions; deterministic fallback |
| Generator | `generator.generate` | `AgentPayload` + typed `artifact` |
| Verifier | `verifier.verify` | `VerificationResult` (score, issues, pass/fail), one regeneration |
| Orchestrator | `orchestrator.build_module` | `PipelineOutcome` |
| Tutor | `orchestrator.tutor_turn` | conversational `AgentPayload` |
| Structured | `orchestrator.structured_turn` | quiz/game/lesson plan |
| Streaming | `orchestrator.stream_tutor_reply` | token deltas + final payload |
| Image | `orchestrator.image_tutor_reply` | vision reply |
| Judge | `judge_word_order` | alternative word-order acceptance |
| Moderation | `moderation.check` / `check_agent_payload` | flagged/reason |

### 7.3 Content pipeline

```mermaid
flowchart LR
  P["Teacher prompt"] --> PL["Planner<br/>plan()"]
  PL --> G["Generator<br/>generate()"]
  G --> V["Verifier<br/>verify()"]
  V -->|"passed"| OK["PipelineOutcome<br/>verified"]
  V -->|"errors + attempt 1"| G2["Generator<br/>regenerate with guidance"]
  G2 --> V2["Verifier"]
  V2 -->|"passed"| OK
  V2 -->|"still failing"| NR["needs_review"]
  OK --> MOD["Moderation"]
  NR --> MOD
  MOD --> PERSIST["content_service.create_module"]
  PERSIST --> VER["version_service.create_version"]
```

**Confirmed:** two attempts total (initial + one regeneration) (`orchestrator.py:577`); `PASS_THRESHOLD = 0.7` (`verifier.py:19`); errors are weighted 0.35 and warnings 0.06 (`:190`); artifact type must match module type (`:166-172`).

### 7.4 Typed artifact contract

`app/schemas/artifact.py` defines `MiniAppArtifact`, `FlashcardArtifact`, `GameArtifact`, `QuizArtifact`, `ExamArtifact` and the `Artifact` union. The generator is instructed to emit an `artifact` whose `type` matches the module (`generator.py:30-52`); the verifier enforces it; `ContentModule.artifact_json` stores it.

**Gap:** `ExamArtifact` exists and is verifiable, but `GenerateContentRequest` excludes `exam` (`schemas/content.py:48`), so it cannot be generated through the API; it can only appear via edits or seed data.

### 7.5 Token, cost, and reliability controls

| Control | Implementation |
|---|---|
| Per-user daily ceiling | `observability.check_ceiling` → 429 (`:42-51`) |
| Agent run records | `observability.step_recorder` writes `agent_runs` (`:88-108`) |
| Token budgets | `quiz_max_tokens=900`, `lesson_max_tokens=2600`, `stream_max_tokens=1200` (`config.py:160-175`) |
| Retries | `agent_max_retries=2`, backoff 1.5 s (`config.py:146-147`) |
| JSON retry | `complete_json` retries unparseable output with thinking off |
| Stream liveness | 110 s read/silence, 8 s heartbeat (`config.py:166-169`) |
| Model failover | `ai_model_fallbacks` (`config.py:123-126`) |
| LLM verifier | off by default (`enable_llm_verifier=False`, `config.py:153`) |

### 7.6 Known AI failure modes

- Reasoning models can spend the whole completion budget on hidden reasoning (`finish_reason=length`, empty `content`). The retry path mitigates this; production must set `AI_DISABLE_THINKING` to avoid the extra call.
- `complete_json` can return `{"text_response": raw, "questions": [], "_parse_error": True}` (`llm.py:128`); callers must validate (the job guard does for quiz/game/flashcard).
- Provider model retirement is handled only for "not found" errors; auth/quota/network errors propagate.
- The optional LLM evals judge is dead code (see §10, D8).

---

## 8. Authentication and authorization architecture

### 8.1 Token lifecycle

```mermaid
sequenceDiagram
  participant B as Browser
  participant W as Next.js
  participant A as FastAPI
  participant DB as DB

  B->>W: POST /api/v1/auth/login
  W->>A: proxy
  A->>DB: verify bcrypt hash
  A-->>B: access JWT (body) + refresh JWT (httpOnly cookie)
  B->>B: store access + user in localStorage
  B->>A: API call with Bearer access
  A-->>B: 401 if expired
  B->>A: POST /auth/refresh (cookie)
  A-->>B: new access + rotated refresh cookie
  B->>A: retry original call
```

**Confirmed (read):**
- Access TTL 30 min; refresh TTL 14 days; HS256 (`config.py:86-89`).
- Refresh is httpOnly, `SameSite=Lax`, optional `Secure` via `cookie_secure` (`auth_service.py:77-92`).
- Logout clears the cookie only (`auth.py:82-87`); JWTs are stateless and not revoked.
- Refresh rotation issues a new token but does **not** invalidate the presented refresh token (no jti/denylist) (`auth_service.py:99-114`).
- Default `secret_key = "dev-insecure-change-me"` with **no production guard** found (`config.py:86`; only validators are CSV splitting at `:205-212`). Production must override it.

### 8.2 Authorization layers

1. **Next.js proxy** — optimistic cookie gating for `/dashboard` and `/teacher-studio` only (`proxy.ts:12-40`).
2. **FastAPI dependencies** — `get_current_user` validates the access JWT and loads the user (`deps.py:37-58`); `require_role(...)` enforces roles (`deps.py:61-72`).
3. **Service-level ownership checks** — present for publish/unpublish/share/edit/versions/restore and classroom mutations; **absent** for content reads.
4. **Public token endpoint** — token possession is the authorization (no login for reading).

### 8.3 Role and ownership matrix

| Surface | Who can access | Ownership enforced? |
|---|---|---|
| `POST /auth/signup` | Public; role limited to learner/teacher | n/a |
| `GET/PATCH/DELETE /users/me` | Authenticated self | self |
| `POST /content/requirements/analyze` | teacher/admin | n/a |
| `POST /content/generate*` | teacher/admin | n/a |
| `POST /content/{id}/edit/*` | teacher/admin | **yes** (`edit_service.py:8-14`) |
| `GET /content/{id}/versions` | teacher/admin | **yes** (`content.py:294-295`) |
| `POST /content/{id}/versions/{n}/restore` | teacher/admin | **yes** (`content.py:302-304`) |
| `POST /content/{id}/publish|unpublish` | teacher/admin | **yes** (`publishing_service.py:8-9, 35-36`) |
| `GET /content/{id}/share` | teacher/admin | **yes** (`content.py:334-336`) |
| `GET /content` | any authenticated | **no** (teachers see all; learners see published) |
| `GET /content/{id}` | any authenticated | **no** (teachers see all drafts; learners see published) |
| `GET /content/public/activities/{token}` | Public | token |
| `POST /public/activities/{token}/attempts` | Authenticated | n/a |
| `POST /assessment-attempts/{id}/submit` | Authenticated | **yes** (`learner_id`) |
| `GET /assessment-attempts/{id}` | Authenticated | **yes** (`learner_id`) |
| `POST /quiz/*/answer` | learner/teacher/admin | question ownership for practice |
| `POST /progress/attempts` | Authenticated | **no** (trusts `is_correct`) |
| `POST /users/proficiency-test/score` | Authenticated | **no** (trusts `correct`) |
| `/admin/*` | admin | n/a |
| `/classes/*` mutations | teacher/admin | **yes** (`classroom_service.py:68-72`) |

### 8.4 Confirmed authorization findings

1. **Self-service teacher registration.** `SignupRole = Literal["learner", "teacher"]` (`schemas/auth.py:12`), and `register_user` honours `payload.role` (`auth_service.py:38`). Anyone can obtain teacher privileges and access authoring endpoints.
2. **Cross-teacher content visibility.** `list_modules` defaults to all modules (`content_service.py:117-127`), and `get_module` returns any module to any teacher (`:130-149`). `_can_see_answers` returns `True` for **any** teacher/admin (`:56-60`). A self-registered teacher can therefore read every draft and answer key.
3. **Learner answer-key exposure via the authenticated module API.** `_serialize` always includes `artifact=json.loads(module.artifact_json)` regardless of `include_answers` (`:52`). For learners, `get_module` swaps in the published artifact (`:144-149`) and returns it with `include_answers=False`; the `ModuleOut.questions` answers are nulled, but the artifact's quiz `answer`/`explanation` fields are not. `GET /content` for learners also returns the artifact (`:117-127`, `content.py:429-430`). The public token endpoint sanitizes correctly (`content.py:341-361`), so the leak is on the authenticated endpoints.
4. **Client-asserted mastery.** `RecordAttemptRequest.is_correct` is accepted and passed through (`schemas/progress.py:48-55`, `progress.py:44-59`). A learner can self-report correct answers and inflate mastery/XP/level.
5. **Client-asserted placement level.** The proficiency score endpoint accepts `{level, correct}` from the client and sets `level_locked=True` (`users.py:72-86`, `proficiency_service.py:65-80`).
6. **Inconsistent route gating.** `/classroom`, `/improvements`, `/admin` are not in the proxy matcher; they rely on API 403s and client-side checks.

### 8.5 What is done well

- Password hashing with bcrypt (`security.py:19-32`).
- Refresh token kept out of JS (`auth_service.py:77-92`).
- Login failure throttling via optional Redis with in-process fallback (`auth.py:34-47`, `core/cache.py`).
- Ownership checks on all destructive publication/edit/version/classroom operations.
- Assessment attempts pin the published version and grade server-side (`assessment_service.py:29-70`).

---

## 9. External services and integrations

| Integration | Direction | Implementation | Status |
|---|---|---|---|
| LLM provider (OpenAI-compatible; NVIDIA in prod) | outbound HTTPS | `httpx` client, `AI_BASE_URL`, `AI_API_KEY`, model + fallbacks (`llm.py`, `config.py:112-126`) | Active |
| LibriVox / archive.org audio | outbound URLs in curated catalog | `listening_service.py:37-40` (URLs HEAD-verified per comment) | Active |
| YouTube embeds | outbound URLs | `video_service.py` (TED-style video path) | **Broken**: module import fails (`PY`) |
| Redis | optional outbound | `core/cache.py` (cache, login rate limit) with in-process fallback | Optional |
| Next.js API proxy | internal | `/api/:path*` → `API_BASE_URL` (`next.config.ts`) | Active |
| Render | deployment platform | `render.yaml`/Docker; legacy host redirect (`next.config.ts`) | Active |
| Email / SMTP | — | none found | Absent |
| Payments / billing | — | none found | Absent |
| Object storage / S3 | — | none found; attachments are DB `Text` (`chat_attachment.py`) | Absent |
| Sentry / APM | — | none found; structured logs + `agent_runs` | Absent |
| Google Fonts / external CSS | browser | Next font pipeline | Inferred |

**Confirmed (read):** the only outbound HTTP client is `httpx` in `agents/llm.py`; the only optional network dependency is Redis. No `smtplib`, `sendgrid`, `stripe`, `boto3`, or `sentry_sdk` imports were found.

---

## 10. Architectural weaknesses and unnecessary coupling

Severity: **S1** = security/data exposure; **S2** = correctness/reliability; **S3** = maintainability/scalability.

| ID | Sev | Finding | Evidence | Impact |
|---|---|---|---|---|
| D1 | **S1** | Learner-facing content APIs return unsanitized quiz/exam artifacts (answer keys) | `content_service.py:18-53` (artifact always serialized), `:144-149` (published artifact swap), `content.py:419-433`; sanitizer only on public route `:341-361` | Any authenticated learner can read correct answers for published quizzes/exams via `GET /content` or `GET /content/{id}`. |
| D2 | **S1** | Anyone can self-register as a teacher | `schemas/auth.py:9-19`, `auth_service.py:30-46` | Teacher-only authoring and (with D3) cross-teacher content access are open to the public. |
| D3 | **S1** | Any teacher can read every module and answer key; no tenancy/ownership on reads | `content_service.py:56-60, 117-127, 130-149` | Cross-teacher draft/answer exposure. Combined with D2, full content disclosure. |
| D4 | **S1** | Learner mastery and placement level are client-asserted | `schemas/progress.py:48-55`, `progress.py:44-59`, `users.py:72-86`, `proficiency_service.py:65-80` | Learners can fabricate progress/level; analytics and adaptive level become untrustworthy. |
| D5 | **S2** | OpenAPI/docs broken; `no-store` header never applied | `content.py:6` (no `Response` import), `:364` (`response: Response = None`); runtime: `app.openapi()` raises, `/openapi.json` 500, route has a `response` query param | No API docs/client generation; public activity responses may be cached by intermediaries. |
| D6 | **S2** | Version restore is partial; versions snapshot only `artifact_json` | `models/content_version.py:10-19`, `version_service.py:12-23, 31-35`; public returns current `body` `content.py:381-387` | Restoring a version does not restore body/questions/verification; published page can mix current body with old artifact. |
| D7 | **S2** | `video_service.py` cannot be imported; the UI still offers video | literal `PY` at `video_service.py:343`; import at `content.py:170`, `content_jobs_service.py:113`; UI option `teacher-studio/page.tsx:344` | Video generation always fails (500 or job error). |
| D8 | **S2** | Optional LLM eval judge never runs | `evals_service.py:381` unpacks `LLMResult` into 3 vars; `LLMResult` is a dataclass (`llm.py:95-105`); `except Exception` swallows it (`:396-397`) | Eval scores silently fall back to deterministic-only; no one notices. |
| D9 | **S2** | Job restart recovery writes `status="failed"`, outside the `running|done|error` contract | `main.py:39-43`; contract `schemas/content.py:68`; terminal values `content_jobs_service.py:154, 173`; poll loop only exits on done/error `teacher-studio/page.tsx:232-240` | After a restart, the Studio spinner runs until the 8-minute deadline instead of failing fast. |
| D10 | **S2** | Publish does not require verification, and can publish without a snapshot | `publishing_service.py:10-18` sets `published` regardless; `content_service.py:109-113` swallows version-creation errors | `needs_review` content can be published; if version creation failed, publish yields a module whose public/assessment endpoints 404 (`content.py:368`, `assessment_service.py:21`). |
| D11 | **S2** | Exam assessment supported by backend, not renderable by the public UI | `assessment_service.py:12-16` supports `sections`; public page only reads `artifact.questions` (`:26-27`) | Exam attempts start with zero questions; submission impossible/empty. |
| D12 | **S2** | Frontend reads version fields the backend never returns | `teacher-studio/page.tsx:655`; `ModuleOut` lacks `current_version_id`/`published_version_id` (`schemas/content.py:24-41`); client type includes them (`lib/api.ts:342-343`) | "Unpublished changes available" never displays; publish-state UX is misleading. |
| D13 | **S2** | `edit_apply` accepts unvalidated artifact shapes; type check is a no-op | `edit_service.py:33-39` (`if ...: pass`) | Edits can change artifact type or omit required fields, producing renderer crashes or invalid public content. |
| D14 | **S3** | Content generation uses a daemon thread per job; no queue/backpressure | `content_jobs_service.py:60-61` | Unbounded concurrent provider calls under load; jobs die with the process; no cross-worker coordination. |
| D15 | **S3** | In-memory job cache is per-process; only DB status is authoritative | `content_jobs_service.py:12-14, 64-75` | Step history is lost across workers/restarts; polling `steps` is unreliable. |
| D16 | **S3** | Three status vocabularies | module `draft/pending/published` (`models/content.py:31`); job `running/done/error` (plus `failed`); verification `verified/needs_review`; attempt `started/graded` | Consumers must special-case each; D9 is a direct symptom. |
| D17 | **S3** | Duplicate artifact-type validation in two places | `verifier.py:166-172`, `content_jobs_service.py:137-144` | Divergent rules/messages; one can reject what the other accepts. |
| D18 | **S3** | N+1 in chat session listing | `chat_service.py:26-46` | One query per session; degrades with history growth. |
| D19 | **S3** | Account deletion relies on FK cascade for attachments; SQLite enforcement off | `account_service.py:310` deletes `ChatHistory`; no `ChatAttachment` delete; SQLite session has no `PRAGMA foreign_keys=ON` (`db/session.py`); migration FK has `ondelete=CASCADE` (`e1a2b3c4d5e6`) | On SQLite, deleting an account leaves orphaned attachment blobs/PII; Postgres cascades. |
| D20 | **S3** | Monolithic pages/components and hand-written API types | `app/page.tsx` 1350, `lib/api.ts` 1250, `dashboard/page.tsx` 780, `CompanionTab.tsx` 1193 | High change coupling; contract drift (D12) is a symptom; no frontend tests. |
| D21 | **S3** | Dev schema self-heal diverges from Alembic | `main.py:31-33, 49-78`; Stage 1 found local DB stale | "Works on my machine" schema states; migrations are not exercised on dev startup. |
| D22 | **S3** | Stateless JWTs with no revocation; refresh rotation does not invalidate the old token | `auth_service.py:99-114`; no jti/denylist storage | A stolen refresh token remains valid until expiry, even after rotation/logout. |
| D23 | **S3** | Default JWT secret with no production guard | `config.py:86` | If `SECRET_KEY` is not set in production, tokens are forgeable. |

### 10.1 Coupling hot spots

1. **`content_service` ↔ `version_service` ↔ `publishing_service`** — publish assumes a version exists; version creation is best-effort inside module creation. This is the root of D10/D6.
2. **`content.py` router ↔ `content_service` private `_serialize`** — routers call a private function to build responses (`content.py:312, 321, 330`), so serialization rules (including the D1 leak) are enforced only by convention.
3. **`teacher-studio` ↔ backend status contract** — the UI hardcodes stage labels and terminal statuses (`:206-240`), duplicating backend strings.
4. **`lib/api.ts` ↔ Pydantic schemas** — manually mirrored types (`ContentModule`, `AssessmentResult`, `PublicActivityResponse`) with no generated client; D12 is the resulting drift.
5. **`assessment_service` ↔ `quiz_service`** — two server-side grading implementations with different data sources (published version artifact vs `ModuleQuestion` rows).
6. **`evals_service` ↔ `llm.complete_json`** — a return-type change was not propagated to the judge (D8), and the broad `except` hid it.

### 10.2 Prioritised recommendations (no implementation in this stage)

1. **Fix D1/D3:** sanitize artifacts for every non-teacher response; add ownership/tenancy to content reads or explicitly document a single-tenant trust model.
2. **Fix D2:** gate teacher registration (invite/admin approval) or treat all teachers as trusted operators by design.
3. **Fix D4:** move correctness/level decisions server-side; accept only answer selections and derive `is_correct`.
4. **Fix D5:** import `Response` (or use `Response` injection correctly) and restore OpenAPI; add a test that `app.openapi()` succeeds.
5. **Fix D6/D10:** version the full content snapshot (body/questions/verification) and require a version + verification before publish.
6. **Fix D7:** either repair `video_service` or remove the UI option until it is implemented.
7. **Fix D9/D16:** unify status vocabularies and map restart recovery to `error` (or add a `failed` terminal branch in the UI).
8. **Fix D11/D12:** make the public page read `sections` for exams; return version fields from `ModuleOut` or remove them from the client type.
9. **Fix D8:** use `result.data` from `LLMResult`; add a unit test for the judge.
10. **Address D14/D15** before horizontal scaling: replace threads with a real queue/worker or document single-instance deployment.

---

## Appendix A — Runtime verification log

| Check | Result |
|---|---|
| Registered routes | **91** (including 5 system/docs routes) |
| `app.openapi()` | **Raises** `PydanticUserError` on `ForwardRef('Response')` |
| `GET /openapi.json` via ASGI | **500** |
| `GET /health` via ASGI | **200** `{"status":"ok", ...}` |
| `import app.services.video_service` | **`NameError: name 'PY' is not defined`** at line 343 |
| Public activity route query params | `[('response', "ForwardRef('Response')", None)]` |
| Backend test suite (Stage 1 baseline) | 197 passed, 0 failed |
| Frontend typecheck/lint/build (Stage 1 baseline) | Passed / 0 errors (10 warnings) / succeeded |

No browser E2E run was performed; no browser test infrastructure is configured.

## Appendix B — Primary files read

**Frontend:** `app/layout.tsx`, `app/page.tsx`, `app/dashboard/page.tsx`, `app/teacher-studio/page.tsx`, `app/public/activities/[token]/page.tsx`, `app/login/page.tsx`, `app/signup/page.tsx`, `components/layout/AppShell.tsx`, `components/studio/ArtifactRenderer.tsx`, `components/dashboard/*`, `lib/auth.ts`, `lib/api.ts`, `proxy.ts`, `next.config.ts`.

**Backend core:** `app/main.py`, `app/api/v1/router.py`, `app/api/v1/routers/{auth,users,chat,content,quiz,classroom,progress,admin,agents,iteration,feedback,listening}.py`, `app/core/{config,deps,security}.py`, `app/db/{base,session}.py`, `app/schemas/{artifact,content,agent,quiz,requirements,auth,progress,editing,user}.py`, `app/models/{content,content_version,content_job,assessment_attempt,chat,chat_attachment,user,progress,classroom,practice}.py`.

**Backend services/agents:** `content_service.py`, `content_jobs_service.py`, `version_service.py`, `edit_service.py`, `publishing_service.py`, `assessment_service.py`, `quiz_service.py`, `chat_service.py`, `auth_service.py`, `observability.py`, `proficiency_service.py`, `progress_service.py`, `account_service.py`, `evals_service.py`, `classroom_service.py`, `listening_service.py`, `video_service.py`, `agents/{llm,planner,generator,verifier,orchestrator,providers,moderation,judge}.py`.

**Infrastructure:** `apps/web/next.config.ts`, `apps/web/proxy.ts`, `apps/api/alembic/versions/e1a2b3c4d5e6_chat_attachments.py`, `apps/api/alembic/versions/h4d5e6f7a8b9_content_module_versions.py`, `README.md`.
