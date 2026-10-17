# ASSET — Architecture Review & Improvement Plan

> **ASSET** = *Autonomous System for Student & Educator Transformation*
> Transform English education with autonomous AI agents: teachers generate customized
> lessons, games and exams in seconds; students get a fully adaptive learning loop.
>
> Status: **v2 — audit + target architecture + phased delivery (Phases 0–6 implemented)**
> Scope: `apps/web` (Next.js 16 / React 19) and `apps/api` (FastAPI / SQLAlchemy).

---

## Status — progress log

_Updated as work lands._

**Decisions locked:** monorepo · local dev now, Linux VPS later · PostgreSQL for
production (SQLite for dev) · drive the whole roadmap.

| Phase | Status | Notes |
|---|---|---|
| 0 — Hygiene & monorepo | ✅ Done | `apps/web` + `apps/api`; root `.gitignore`, `README.md`, `.env.example` files; stray zero-byte artifacts removed. |
| 1 — Security & auth | ✅ Done | JWT access/refresh, `get_current_user` / `require_role`, IDOR fixed, CORS allow-list, `/health` sanitized, real error mapping (no masked failures), tests. |
| 2 — Backend restructure | ✅ Done | `app/` package: routers → services → models/schemas; typed settings; Alembic baseline; API versioned under `/api/v1`. |
| 3 — Frontend integration | ✅ Done | Typed `lib/api.ts`, session helpers + auth cookie, `proxy.ts` route gating (Next 16 `middleware`→`proxy`), login/signup/teacher-studio/dashboard rewired, logout, real progress & library data, attempts recorded server-side. |
| 4 — Agent platform | ✅ Done | Planner→Generator→Verifier pipeline (retries/timeouts, verifier repairs); **fully server-side grading** (answer keys never sent to learners); mastery + `LearnerAgentMemory` write/read; adaptive difficulty; SSE streaming tutor; moderation denylist; per-user daily LLM ceiling; agent-step observability (`agent_runs`). |
| 5 — Classroom loop & analytics | ✅ Done | `classes`/`enrollments`/`assignments` models + join codes; teacher Classroom Control UI (create class, assign published modules); student assignments on the dashboard with inline server-graded practice; real class analytics (skill mastery, hardest items, at-risk learners, roster, completion). |
| 6 — DevOps, DB & performance | ✅ Done | `docker-compose.yml` (postgres + redis + api + web) + production Dockerfiles; GitHub Actions CI (lint, typecheck, `next build`, `pytest`, `alembic upgrade` on Postgres, image builds); Postgres-ready engine (psycopg3, pooling, UTC sessions); optional Redis for cross-process rate limiting; structured JSON logging + request IDs + liveness/readiness probes. |
| 7 — Scale & polish | ✅ Complete | **7A** a11y + i18n (English + Persian/RTL). **7B** admin role, audit log, moderation + usage dashboards. **7C** data export, account erasure, retention purge. Plus a load-test script and caching/scaling strategy. Remaining ideas are tracked under "Deliberate follow-ups". |
| 8A — Agent memory & skill substrate | ✅ Done | Append-only `agent_memories` store (episodic/semantic/preference/error) with recency × importance × relevance retrieval, plus SM-2-style spaced repetition on `skill_mastery` (`interval_days`/`ease`/`due_at`) — the agent can now ask "what is due today?". |
| 8B — Skill registry | ✅ Done | Capabilities are declared data (`app/agents/skills.py`): `{name, subject, triggers, mode, kind, prompt, handler}`. The orchestrator routes through the registry instead of hardcoded regexes; adding a skill (even **outside English**) is a registry entry. Ships a deterministic non-English `math_drill` (`0.7s`, no model call). |
| 9 — UI/UX system | ✅ Complete | **9A ✅** design system (`components/ui/`) + light/dark theming (cookie-driven, no flash) + auth pages rebuilt; proficiency level is learner-only. **9B ✅** Teacher Studio rebuilt on the system. **9C ✅** dashboard decomposed into `components/dashboard/*` (controller page + pure tab views) and themed. **9D ✅** `classroom`, `admin` and the legal pages (`about`/`terms`/`privacy`) migrated onto tokens — every route except the deliberately dark landing page now follows the theme. **9E ✅** the learner owns their proficiency level, the agent speaks at it, and fill-in-the-blank becomes a real activity. |
| 10 — Learner profile & level control | ✅ Done | `users.level_locked` (migration `e7b2c9d4f013`): a level the learner picks by hand is pinned so the adaptive engine cannot silently undo it, and the switch hands control back. `_LEVEL_VOICE` gives the tutor concrete per-level speaking rules (sentence length, vocabulary, idiom density) on top of the CEFR content guide, with an explicit i+1 instruction. `fill_blank` registered as a cloze MCQ skill. |

**Verification so far:** backend `pytest` → 66/66 green (auth + grading + Phase 4
agent-platform + Phase 5 classroom + Phase 6 infra + Phase 8 memory/skills suites);
`next build` succeeds
(Proxy registered; 12 routes incl. `/classroom`, standalone output; `tsc --noEmit`
and ESLint clean). Live smoke tests confirmed: real pipeline generation (`confidence 0.99`, `verified`), teacher
sees answer key / learner gets `null`, server-side grading (correct + incorrect +
explanation), memory write, SSE streaming deltas, chat-quiz `quiz` event and
practice-question grading, and the full teacher→class→assignment→learner→analytics
loop (completion 100%, avg accuracy 100%). New backend entrypoint:
`uvicorn app.main:app --reload --port 8000` (run from `apps/api`).

**Phase 4 notes / conventions:**
- New tables: `practice_questions` (server-side answer keys for chat quizzes),
  `agent_runs` (observability + cost ledger). New columns:
  `module_questions.skill`, `content_modules.verification`.
- New endpoints: `POST /api/v1/quiz/practice/{id}/answer`,
  `POST /api/v1/quiz/modules/{id}/answer`, `POST /api/v1/chat/stream` (SSE),
  `GET /api/v1/progress/memory`, `GET /api/v1/progress/agent-runs`.
- LLM access is centralized in `app/agents/llm.py` (structured JSON + streaming +
  bounded retries). Provider-agnostic (OpenAI-compatible): currently NVIDIA NIM
  via `AI_BASE_URL` + `AI_MODEL_NAME`.

**Phase 5 notes / conventions:**
- New tables: `classes` (join code is the student entry point), `enrollments`,
  `assignments` (unique per class+module; only published modules can be assigned).
- Endpoints: `POST/GET /api/v1/classes`, `POST /api/v1/classes/join`,
  `GET /api/v1/classes/mine`, `GET /api/v1/classes/{id}`,
  `GET/POST /api/v1/classes/{id}/assignments`,
  `GET /api/v1/classes/{id}/analytics`, `GET /api/v1/assignments/mine`.
- Analytics are computed from real `attempts` + `skill_mastery` joins (no mock
  data): skill averages, hardest items, at-risk learners (accuracy < 50%, ≥3
  attempts), completion rate and roster.
- Teacher UI lives at `/classroom`; students get an assignments panel on the
  dashboard hub with inline, server-graded practice.

**Phase 6 notes / conventions:**
- **Local dev is unchanged** (SQLite, single process, no Redis). Everything new
  is additive and opt-in via env.
- **Docker**: `docker-compose.yml` at the repo root boots Postgres 16 + Redis 7 +
  the API + the web app. `apps/api/Dockerfile` runs `alembic upgrade head` then
  `uvicorn`; `apps/web/Dockerfile` ships a Next.js `standalone` bundle (enabled in
  `next.config.ts`). The web rewrite target (`API_BASE_URL`) is baked at image
  build time (`http://api:8000`).
- **Postgres**: `apps/api/requirements/base.txt` now installs `psycopg[binary]`;
  `DATABASE_URL=postgresql+psycopg://…` switches the engine (SQLite stays the
  default). The engine pins the PG session to UTC and enables pooling
  (`DB_POOL_SIZE`/`DB_MAX_OVERFLOW`). Migrations are unchanged and run on both.
- **Redis (optional)**: set `REDIS_URL` for cross-process state; otherwise an
  in-process fallback is used (`app/core/cache.py`). Used for failed-login
  throttling (`LOGIN_RATE_LIMIT` / `LOGIN_RATE_WINDOW_S`) keyed by email + client.
- **Logging/observability**: `app/core/logging.py` (JSON or text; `LOG_JSON`),
  `app/core/middleware.py` (pure-ASGI request-id + access logs — streaming-safe),
  `GET /health` (liveness) and `GET /health/ready` (DB readiness). Correlate by
  the `X-Request-ID` response header.
- **CI** (`.github/workflows/ci.yml`): API job runs `alembic upgrade head` and
  `pytest` against a real Postgres service; web job runs lint + `tsc` + build; a
  third job builds both Docker images.
- **Deferred**: `pgvector`/RAG is intentionally not added yet (no RAG in the
  agent pipeline); add the extension when RAG lands in Phase 7.

**Phase 7A notes (accessibility + i18n):** see `docs/ACCESSIBILITY_AND_I18N.md`.
- **a11y**: global `:focus-visible` ring + `prefers-reduced-motion` handling and a
  skip link in `app/globals.css` / `app/layout.tsx`; `htmlFor`/`id` label
  association; `role="alert"` error banners; `aria-label`/`aria-hidden` on
  icon-only controls; `aria-current` on nav; `aria-busy` on async submit.
- **i18n**: dependency-free provider (`lib/i18n/`) using `useSyncExternalStore`
  over a locale cookie, so pages stay **statically prerendered**. Catalogs are
  **English + Persian** (`fa`, RTL). `t(key, fallback)` keeps untranslated UI
  working, so migration is incremental. `<html lang/dir>` stay in sync.
- **Compliance decision**: implement a **generic baseline** (data export, account
  erasure, audit log) rather than a regime-specific design; refine later if a
  specific regime (GDPR/KVKK/COPPA) is confirmed.

**Phase 7B notes (admin tooling):** see `docs/ADMIN.md`.
- **Role model**: self-signup is restricted to `learner`/`teacher` (the API no
  longer accepts `role="admin"`); admin is granted only via the `ADMIN_EMAILS`
  allow-list or `python -m app.cli promote` — closing a privilege-escalation hole.
- **Endpoints**: `/api/v1/admin/{stats,users,modules,usage,usage/users,
  users/{id}/runs,audit-logs}` behind `require_role("admin")`; guards against
  self-demotion; content status changes reuse `content_service`.
- **Audit log**: new append-only `audit_logs` table (migration `c1a9f3d2e6b7`)
  via `app/services/audit.py`; records role/level changes, module moderation and
  CLI actions. Basis for the Phase 7C export/erasure trail.
- **Cost dashboard**: `/admin/usage` aggregates `agent_runs` per UTC day
  (runs + prompt/completion tokens). Phase 15 additions close the rest of the
  admin-visibility ask: `/admin/usage/users` gives **per-user** token totals +
  activity (runs/chats/attempts/last-active, listed even for zero-activity
  users), and `/admin/users/{id}/runs` drills into one learner's exact agent
  steps — audited (`admin.user.runs_viewed`) and surfaced as the Admin console's
  **Usage** tab with an expandable run log. Passwords and raw tokens stay
  permanently out of admin scope (bcrypt one-way / httpOnly cookie — see
  `docs/ADMIN.md`).
- **Config fix**: pydantic-settings (<2.3) JSON-decodes `list` fields before
  validators; `cors_origins`/`admin_emails` now use a CSV-aware env source so the
  documented comma-separated format actually works (JSON arrays still accepted).

**Phase 7C notes (data export / erasure / retention):** see `docs/DATA_AND_PRIVACY.md`.
- **Export**: `GET /users/me/export` returns one JSON document covering profile,
  attempts, mastery, agent memory, chat, practice questions, classes, authored
  modules, agent usage and the user's audit trail (`export_schema_version`); the
  export is itself audited (`user.exported`).
- **Erasure**: `DELETE /users/me` deletes personal data and anonymizes what must
  survive (`agent_runs.user_id`, `audit_logs.actor_id` → null), writing a
  `user.erased` audit entry without PII. Deletion order respects FKs (Postgres-safe).
- **Retention**: `app/services/retention.py` + `python -m app.cli purge` and
  `POST /admin/maintenance/purge` (both audited); windows from
  `RETENTION_CHAT_DAYS` / `RETENTION_AGENT_RUN_DAYS`.
- **UI**: Settings → *Data & privacy* has "Download my data" and a confirmed
  "Delete my account".

**Phase 8A notes (agent memory & spaced repetition):**
- New table `agent_memories` = an append-only store of what the agent learns about
  a learner: `kind` (`episodic`/`semantic`/`preference`/`error`), `content`,
  `skill`, `importance` (1–5), `source_ref`, `tags`, `uses`, `created_at`. It is
  distinct from `learner_agent_memories`, which stays the one-row *profile*
  (current weakness + strategy).
- Retrieval lives in `app/services/memory_service.py` and is deterministic (no LLM):
  `score = relevance(0.35–1.0) × importance(0.6–1.0) × recency` (exponential decay,
  14-day half-life). `retrieve()` returns the top-k; `render_context()` folds the
  top memories **and** the skills due for review into one prompt block the tutor
  reads (wired into `_memory_context` in the chat router).
- `consolidate()` folds ≥3 repeated `error` memories for one skill into a single
  `semantic` fact, so memory stays bounded as a learner keeps practising.
- `skill_mastery` gained `interval_days`, `ease`, `last_practiced_at`, `due_at`.
  `progress_service.schedule_review()` widens the interval on a correct answer
  (1 → 3 → interval × ease) and resets it on a mistake; `record_attempt()` records
  an `error` memory whenever a graded answer is wrong. `due_skills()` answers
  "what should this learner review today?".
- New data is included in the compliance surface: `GET /users/me/export` gains
  `agent_memories`, and `DELETE /users/me` erases the table.

**Phase 8B notes (skill registry):**
- `app/agents/skills.py` declares every capability as a `Skill` dataclass
  (`name`, `subject`, `title`, `description`, `mode`, `triggers`, `kind`, `prompt`,
  `handler`). `match()`/`structured()` reproduce the previous intent regexes
  exactly, so `wants_quiz` / `wants_game` semantics are unchanged.
- The orchestrator no longer holds prompt branches: `_tutor_system_prompt` appends
  the matched skill's own `prompt`, and `structured_turn()` prefers a skill's
  deterministic `handler` over the model. **Adding a capability = registering a
  `Skill`**, with no change to the orchestrator.
- Built-ins: `quiz`, `word_order` (generative, English) and `math_drill`
  (deterministic handler, **non-English**) plus the conversational `tutor` default.
  The math drill answers in ~0.7s with **zero** tokens — proof that the platform is
  no longer limited to English-learning features.
- Registering a skill is enough: `orchestrator.wants_quiz("give me a conjugation
  drill")` flips from `False` to `True` the moment such a skill is registered
  (covered by a test).

### Deliberate follow-ups (tracked, not yet done)

**Phase 9 — UI/UX system (frontend).**
- **Design system:** `components/ui/` holds `Button`, `Card`/`CardHeader`/`StatCard`,
  `Badge`, `Alert`, `Field` (`TextField`/`TextAreaField`/`SelectField`),
  `EmptyState`, `Spinner`, `PageHeader`. Pages compose these instead of hand-rolled
  Tailwind, so styling has one source of truth.
- **Theming:** class-based `dark:` (`@custom-variant`) driven by an `asset_theme`
  cookie, not the OS setting. Semantic tokens live in `app/globals.css`
  (`--background`/`--surface`/`--border`/`--foreground`/`--muted`, overridden under
  `.dark`) and are exposed as `bg-surface`, `text-muted`, `border-border`, … .
  `lib/theme` mirrors the i18n provider (`useSyncExternalStore` over the cookie) and
  `THEME_INIT_SCRIPT` applies the class **before paint**, so there is no flash.
  Default is dark; light is opt-in via `components/ThemeToggle`.
- **Auth pages:** share `components/auth/AuthShell` (ambient gradient, desktop brand
  panel, glass card). **Proficiency level is a learner-only attribute** — choosing
  *Teacher* at signup hides the field and omits `level` from the request, so a
  teacher is never assigned a learner value (`api.signup` types `level` optional).
- **New pages must use the tokens, not raw `slate-*`/`white`** — otherwise they will
  look correct in dark but ignore light mode.
- **Dashboard** is decomposed: `app/dashboard/page.tsx` is the controller (all
  state/handlers); `components/dashboard/*` are pure views (`Sidebar`, `TopBar`,
  `HubTab`, `LibraryTab`, `CompanionTab`, `ProgressTab`, `ProfileTab`,
  `SettingsTab`, `PracticeModal`, `McqCard`). `McqCard` is the single
  multiple-choice renderer used by both the chat and the practice overlay, so
  grading UI can't drift between them.

- ~~Migrate `classroom`, `admin` and the legal pages onto the design system + tokens.~~ Done in 9D.
- `users.level` is still `NOT NULL`; it is hidden for teaching accounts but the row
  keeps a stale value. Making it nullable/role-aware is the remaining half of that job.
- ~~Move refresh token from localStorage to an httpOnly cookie.~~ Done: the
  refresh JWT is issued as an httpOnly `SameSite=Lax` cookie (`asset_refresh`)
  and rotates at login/refresh; bodies carry the access token only, and the old
  inline-body variant stays for non-browser clients. localStorage now holds just
  the short-lived access token (legacy sessions are tolerated).
- `POST /progress/attempts` remains for backwards compatibility; the dashboard now
  grades through `/quiz/*` instead. Retire it once no client depends on it.

### Phase 9E — the learner owns their level, and the agent speaks at it

A profile page that *displayed* the level but never let anyone change it, plus a tutor
that replied in one fixed register whatever the level said. Covered by
`tests/test_phase9b_profile_level.py` and a live end-to-end check.

- **The level is editable, and the choice sticks.** `PATCH /users/me` accepted
  `level` all along, but the profile rendered it `disabled readOnly` and the save
  handler only ever sent goals and interests — so the value was frozen at whatever
  signup produced. The Profile tab is rebuilt around three level cards that state
  what the tutor will actually do at each level (A1–A2 / B1–B2 / C1–C2), and the
  choice is saved. `UserUpdate.level` is now a `Literal`, so `"Fluent-ish"` is a 422
  instead of a silently stored string.
- **A deliberate choice is not silently undone.** Adaptation judges all-time
  accuracy, so a learner who picked a level below their history would have been
  promoted on their very next answer. New column `users.level_locked`: sending
  `level` alone pins it (the safe default for any API client), and the "Let ASSET
  adjust my level automatically" switch sends `level_locked` explicitly to hand
  control back. `_finalize` skips the adaptive policy while a level is pinned.
- **The agent speaks *at* the level, not merely *about* it.** `_LEVEL_VOICE` adds
  concrete register rules to the tutor prompt — Beginner: sentences of about a
  dozen words, high-frequency words, present/simple past, new words glossed inline;
  Intermediate: compound sentences, roughly one idiom per reply; Advanced: no
  simplification, subordinate clauses, push back on vague claims — plus an explicit
  "pitch one small step above (i+1), follow them up if they write above their level,
  drop back down immediately if they struggle". Measured live with an identical
  prompt: Beginner replied with a 16-word longest sentence, Advanced with 34 words
  and "nuanced discussion / debate current events".
- **Fill-in-the-blank exists again.** The previous batch removed
  `fill in the blank` from the word-order triggers (it produced word games for a
  cloze request) but left nothing in its place. `fill_blank` is now a registered
  cloze skill (`kind="mcq"`, gap written as `____`), reachable by phrase or by the
  new Companion pill, and verified to return three gapped items that grade
  server-side with the key withheld from the learner.
- **The last dark-only pages are gone.** `classroom` and `admin` are rebuilt on
  `components/ui/*` and the design tokens, and `about`/`terms`/`privacy` share a new
  `components/legal/LegalShell.tsx`. All five follow the theme, carry the theme
  toggle, and were checked in both modes (light `#f5f6fb` / dark `#030712`). The
  landing page stays dark on purpose.

### Phase 9 — agent quality & fairness (backend + companion)

Fixes for four real defects reported from use, all covered by
`tests/test_phase9_agent_quality.py`.

- **Fair word-order grading.** A word-order exercise frequently has more than one
  grammatical answer ("The CEO outlined the strategic vision for sustainable
  growth." vs "…the vision for sustainable strategic growth."). Grading compared a
  single exact string, so valid sentences were marked wrong. Now
  `grading.is_word_order_attempt` detects an arrangement that uses *exactly the same
  words*, and `app/agents/judge.py` runs one narrow LLM call to decide
  grammaticality, accepting swapped adjectives, a moved adverb and a **fronted time
  adverbial** ("Yesterday she finished the report."). `GradeResult.accepted_alternative`
  reports the outcome and the key is always returned, so the UI can distinguish "your
  order also works" from "wrong". The judge is never sent the reference order
  (anchoring on it made it reject valid swaps) and runs only on a genuine
  reordering — an exact hit, or a match that differs only in punctuation, is free
  (`grading.same_word_order`). Sentence-final punctuation is also detached from the
  last tile so a fronted phrase can actually be built.
- **The fixation had a concrete cause.** `_tutor_system_prompt` injected
  `Goals: 'Professional English mastery'` / `Interests: 'General technology &
  business'` plus `Needs work on Word order` on *every* turn, regardless of what the
  learner said. That is why the agent dragged Chekhov back to word order. Goals and
  interests are now stated only when the learner actually set them, the memory block
  is labelled reference-only, and `_CONVERSATION_RULES` explicitly order the model to
  follow the learner's topic, never steer to word order, and never claim it can only
  produce grammar drills.
- **Teachers are not learners.** The companion becomes a *teaching assistant* for
  `teacher`/`admin` (planning, materials, feedback) instead of a tutor; teachers get
  no learner memory block, and their attempts no longer write learner weaknesses or
  move their level.
- **Broader skills.** `vocab`, `reading` and `transform` are registered, and the
  mis-scoped `fill in the blank` / `hangman` / `anagram` triggers were removed from
  the word-order skill.
- **Real voice input.** `lib/speech.ts` wraps the browser Web Speech API: a mic
  button for speech-to-text and a toggle for spoken replies. No server cost, no API
  key; unsupported browsers degrade to typing with a note.
- **Grading UI.** The client used to optimistically render "❌ Incorrect. Correct
  answer:" (empty) while the request was in flight; grading now shows a pending
  state, and the MCQ correct-option highlight tolerates `"B) apple"` vs `"apple"`.

### Tutor latency & chat activities (post-Phase 7)

- **Tutor latency** — see [PERFORMANCE_AND_SCALING.md](PERFORMANCE_AND_SCALING.md#tutor-latency).
  `AI_DISABLE_THINKING`, an instant `status` SSE acknowledgement, stricter intent
  routing and a reused provider client cut quiz turns from ~17–19s to ~6–9s and
  conversational time-to-first-token from ~8.7s to ~1–4s.
- **Chat activities** — quizzes (`mcq`) and a drag-and-drop **word-order game**
  (`word_order`) render inline in the chat with the answer key kept server-side.
  See [CHAT_ACTIVITIES.md](CHAT_ACTIVITIES.md).
- Deferred: splitting quiz turns into "stream the intro, then the quiz" (would
  show words at ~1s but doubles LLM calls per turn).

---

## 0. How to use this document

- Sections 1–4 describe **where the project is today** and the **risks/gaps** (with file + line evidence).
- Sections 5–9 describe the **target architecture** (repo layout, backend, frontend, agents, data).
- Section 10 is the **phased execution plan** with checkboxes, estimates and acceptance criteria.
- Section 11 is a **"do it today" quick-win list**.
- Section 12 lists **decisions I need from you** before we build.

Nothing here is destructive. Every change is additive or a clearly-scoped refactor.

---

## 1. Current state — what exists today

### 1.1 Stack

| Layer | Technology | Notes |
|---|---|---|
| Frontend | Next.js **16.4** (App Router), React **19.3**, TypeScript 5 | Newer than most public docs — `AGENTS.md` warns APIs differ. Consult `node_modules/next/dist/docs/`. |
| Styling | Tailwind CSS **v4** (`@import "tailwindcss"`), `globals.css` | Single-line global CSS; design tokens not centralized. |
| UI/UX libs | `framer-motion` 14, `lucide-react`, `react-markdown` | Fine. |
| Backend | FastAPI, SQLAlchemy 2.0, Pydantic 2, passlib/bcrypt, `python-jose` | JWT lib installed but **never used**. |
| DB | SQLite (`asset.db`) via `DATABASE_URL`, MySQL optional (`pymysql`) | Schema auto-created by `create_all`; **no migrations**. |
| LLM | `openai` SDK pointed at a configurable `AI_BASE_URL`/`AI_MODEL_NAME` | Provider-agnostic (works with OpenRouter/Groq/etc.). Good. |
| Proxy | `next.config.ts` rewrites `/api/:path*` → `http://127.0.0.1:8000/api/:path*` | **Plus** a hand-written `app/api/hermes/generate/route.ts` that does the same thing for one path. |
| External | `cloudflared` binaries at repo root | For tunneling the dev server. |

### 1.2 Routes / components present

```
app/
  page.tsx                 Landing page (marketing, ~289 lines, client)
  login/page.tsx           Login (client, localStorage session)
  signup/page.tsx          Signup (client)
  dashboard/page.tsx       *** 802-line monolithic client component, 6 inline tabs ***
  teacher-studio/page.tsx  Prompt → generate → "approve" (alerts only)
  about|privacy|terms      Static legal/marketing pages
  api/hermes/generate/     Redundant proxy route (duplicates next.config rewrite)
```

### 1.3 Backend endpoints present (`main.py`, one file, 365 lines)

```
GET  /health
POST /api/auth/signup
POST /api/auth/login
GET  /api/chat/sessions/{user_id}
GET  /api/chat/history/{user_id}?session_id=
POST /api/chat/history
POST /api/hermes/generate          # single "agent" = one LLM call + hardcoded fallback quiz
```

### 1.4 Data models (`models.py`)

`User`, `Content`, `Task`, `TaskSubmission`, `ProgressRecord`, `LearnerAgentMemory`, `ChatHistory`.

**Only `User` + `ChatHistory` are actually used.** `Content`, `Task`, `TaskSubmission`,
`ProgressRecord`, `LearnerAgentMemory` are declared but never read/written — the
"teacher publishes content" and "adaptive analytics" features are UI mock only.
`models.AgentMemory` (line 62) is malformed dead code.

---

## 2. Risk register (found during audit)

Severity: 🔴 critical · 🟠 high · 🟡 medium · 🟢 low

| # | Sev | Issue | Evidence |
|---|---|---|---|
| S1 | 🔴 | **No authentication/authorization anywhere.** Login returns a user object but no token. `python-jose`/`Token` schema exist but are unused. Every data endpoint trusts a client-supplied `user_id`. | `main.py:182-199`, `schemas.py:27` |
| S2 | 🔴 | **IDOR / horizontal privilege escalation.** Any caller can read any user's chat history & sessions by changing the path ID. | `main.py:202-223` |
| S3 | 🔴 | **CORS misconfiguration**: `allow_origins=["*"]` **with** `allow_credentials=True` (invalid + insecure). | `main.py:56-62` |
| S4 | 🔴 | **Errors are masked as success.** `/api/hermes/generate` returns `status:"success"` in the `except` branch, so the client cannot detect failures and monitoring is blind. | `main.py:357-364` |
| S5 | 🟠 | **Secret leakage via `/health`.** Returns `key_preview` (first 6 + last 4 chars of the API key) and provider base URL to any caller. | `main.py:146-159` |
| S6 | 🟠 | **Secrets committed near source.** `asset-backend/.env` (DB URL, `SECRET_KEY`, `AI_API_KEY`) lives in the project tree; backend has **no `.gitignore`** (backend isn't a git repo at all). A leaked `AI_API_KEY` costs money. | `.env`, repo tree |
| S7 | 🟠 | **Quiz answers are evaluated client-side** and the correct answer is shipped to the browser — trivially cheatable; no attempt persistence. | `dashboard/page.tsx:169-218, 559-619` |
| S8 | 🟠 | **No input validation / rate limiting / prompt-injection guard.** `POST /api/chat/history` accepts a raw `dict`; `chat_history` is unbounded; user text goes straight into the system prompt. | `main.py:225-236, 285-290` |
| S9 | 🟠 | **Hardcoded `http://localhost:8000`** in Teacher Studio → bypasses the proxy and breaks in any non-local deploy. | `teacher-studio/page.tsx:23` |
| S10 | 🟡 | **Duplicated API surface**: `next.config.ts` rewrite **and** `app/api/hermes/generate/route.ts` both proxy the same endpoint; two places to keep in sync. | `next.config.ts:9-16`, `route.ts` |
| S11 | 🟡 | **No DB migrations.** `create_all` runs on import; schema drift between dev/prod is unmanaged. | `main.py:52` |
| S12 | 🟡 | **No route protection.** `/dashboard` and `/teacher-studio` are reachable without logging in; role gating is UI-only. | route tree |
| S13 | 🟡→🟢 | **Session in `localStorage`** — now hardened: only the short-lived access token is stored client-side; the refresh token is an httpOnly `SameSite=Lax` cookie rotated at login/refresh with a server-side logout clear. | `lib/auth.ts`, `app/services/auth_service.py` |
| S14 | 🟡 | **No tests, no CI, no type-check/lint gate.** | repo tree |
| S15 | 🟡 | **SQLite in the runtime path**; concurrency and prod scaling unaddressed. | `database.py:11-12` |
| S16 | 🟢 | **Repo hygiene**: zero-byte stray files `cd`, `next`, `npm`, `asset-frontend@0.1.0`, and a stray `app/package.json` (only pins `framer-motion`). | repo tree |
| S17 | 🟢 | **`.env.local` only defines `NEXT_PUBLIC_API_URL`**, which nothing reads (config inconsistent with code). | `.env.local` |

---

## 3. Product gap analysis vs. the stated vision

The marketing promises "autonomous AI agents" and "fully adaptive" learning. Today:

| Promise | Reality |
|---|---|
| Autonomous **agent** pipeline | One prompt template (`main.py:266-283`) + a hardcoded fallback quiz. No planning, no tool use, no verification loop. |
| **Adaptive** difficulty | Difficulty is a static string from the profile. `LearnerAgentMemory` is never written; no mastery model. |
| Teachers **generate & publish** | Generation works; "Approve & Publish" only calls `alert()` (`teacher-studio:148`). `Content`/`Task` tables unused → nothing reaches students. |
| **Deep progress analytics** | Hardcoded mock arrays (`dashboard:711-716`); `ProgressRecord`/`TaskSubmission` unused. |
| Gamification (XP/streak) | Hardcoded `"5 Days"`, `"1,250 XP"` (`dashboard:388-393`). |
| Teacher ↔ student loop | No class/roster/assignment model at all. |

**Conclusion:** the frontend is a strong, polished *demo*; the backend is a working *prototype*.
The plan below turns the prototype into a real platform without discarding what works.

---

## 4. What is already good (keep this)

- ✅ Clean visual language; consistent Tailwind dark theme; framer-motion polish.
- ✅ Provider-agnostic LLM setup via `AI_BASE_URL` + OpenAI-compatible client.
- ✅ Output **normalization engine** (`normalize_agent_payload`) tolerating many model JSON shapes — genuinely useful, keep and unit-test it.
- ✅ Chat session multi-threading already modeled in `ChatHistory` and surfaced in the UI.
- ✅ bcrypt password hashing (correct choice) and MySQL-ready `DATABASE_URL` switch.
- ✅ Graceful degradation when no API key is configured.

---

## 5. Target architecture (overview)

```
                         ┌───────────────────────────────────────────────┐
   Browser ─────────────▶│  Next.js (apps/web)                           │
                         │  • Route groups (marketing)/(auth)/(app)      │
                         │  • middleware.ts → auth + role gating         │
                         │  • TanStack Query + typed API client          │
                         │  • SSE streaming chat                         │
                         └───────────────┬───────────────────────────────┘
                                         │  /api/v1/* (typed, versioned)
                         ┌───────────────▼───────────────────────────────┐
                         │  FastAPI (apps/api)                           │
                         │  api/v1/routers → services → repositories      │
                         │  core/security (JWT) · core/config            │
                         │  agents/  (multi-agent orchestrator)          │
                         └───────┬───────────────────────┬───────────────┘
                                 │                       │
                     ┌───────────▼─────────┐   ┌─────────▼──────────────┐
                     │ PostgreSQL + Alembic │   │ LLM provider (OpenAI-  │
                     │ (+ pgvector for RAG) │   │ compatible, configurable)│
                     └──────────────────────┘   └────────────────────────┘
                                 │
                     ┌───────────▼──────────────┐
                     │ Redis (cache, rate limit, │
                     │ queues, session state)    │
                     └──────────────────────────┘
```

**Guiding principles**
1. **Security first** — identity is server-authoritative; the client never asserts who it is.
2. **Thin routers, fat services** — HTTP layer does validation only; business logic lives in `services/`.
3. **The database is the source of truth** for content, attempts, mastery and analytics (no more mock arrays).
4. **Streaming + structured output** for LLM calls; every agent call has timeout, retry and a typed schema.
5. **Every claim in the UI is backed by a query.** If we show a number, it comes from the DB.
6. **Additive & reversible** — refactors keep the app running at each step.

---

## 6. Target repository structure (monorepo)

Rename the two apps and add shared infra. (Keeps git history via `git mv`.)

```
ASSET/
├─ apps/
│  ├─ web/                     # ← asset-frontend (Next.js)
│  └─ api/                     # ← asset-backend (FastAPI)
│     ├─ app/
│     │  ├─ main.py            # app factory: middleware + router registration ONLY
│     │  ├─ core/
│     │  │  ├─ config.py       # pydantic-settings Settings (single source of env)
│     │  │  ├─ security.py     # JWT create/verify, password hash/verify
│     │  │  ├─ deps.py         # get_db, get_current_user, require_role
│     │  │  └─ logging.py      # structured logging + request id
│     │  ├─ db/
│     │  │  ├─ base.py         # Base + model imports (for Alembic autogenerate)
│     │  │  └─ session.py      # engine, SessionLocal, get_db
│     │  ├─ models/            # user.py, chat.py, content.py, progress.py, classroom.py
│     │  ├─ schemas/           # request/response pydantic v2 models
│     │  ├─ api/v1/routers/    # auth, users, chat, content, classroom, progress, agents
│     │  ├─ services/          # auth_service, chat_service, content_service, grading_service
│     │  └─ agents/
│     │     ├─ orchestrator.py
│     │     ├─ memory.py
│     │     ├─ prompts/
│     │     └─ tools/
│     ├─ alembic/
│     ├─ tests/
│     ├─ requirements/{base,dev}.txt
│     └─ .env.example
├─ packages/
│  └─ shared-types/            # TS types generated from OpenAPI (openapi-typescript)
├─ infra/
│  ├─ docker-compose.yml       # postgres + redis + api + web
│  └─ Dockerfile.{api,web}
├─ docs/
│  └─ ARCHITECTURE_AND_IMPROVEMENT_PLAN.md   # this file
├─ .github/workflows/ci.yml
├─ .gitignore                  # root: .env*, *.db, venv, node_modules, .next
├─ .env.example
└─ README.md
```

Why a monorepo: one PR can change API + UI + types together; shared CI; one `docker compose up`.
The `packages/shared-types` package keeps the frontend typed against the real API contract.

---

## 7. Backend target design

### 7.1 Configuration — one source of truth
Replace the ad-hoc `get_dynamic_env()` file parser (`main.py:19-46`) with typed settings.

```python
# app/core/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./asset.db"
    secret_key: str                      # no default → fail fast if missing
    debug: bool = False
    access_token_ttl_min: int = 30
    refresh_token_ttl_days: int = 14
    cors_origins: list[str] = ["http://localhost:3000"]

    # LLM
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_model_name: str = "gpt-4o"
    ai_request_timeout_s: int = 60

settings = Settings()
```

### 7.2 Authentication & authorization (fixes S1, S2, S3, S5, S13)
- **JWT** access token (short-lived, ~30 min) + refresh token (httpOnly, `SameSite=Lax` cookie or secure store).
- Dependencies: `get_current_user()` and `require_role("teacher"|"admin")`.
- **Every** user-scoped route derives identity from the token, **never** from a path/body `user_id`.
- Password policy (min length, zxcvbn-style entropy optional) + login rate limiting (Redis or `slowapi`).
- `/health` returns only `{status, db, version}` — **never** key material. Move provider diagnostics behind an admin auth check.
- Fix CORS to an explicit allow-list from `settings.cors_origins`.

```python
# app/core/security.py (sketch)
def create_access_token(sub: str, role: str) -> str: ...
def decode_token(token: str) -> TokenPayload: ...

# app/core/deps.py
def get_current_user(token = Depends(oauth2_scheme), db = Depends(get_db)) -> models.User: ...
def require_role(*roles: str):
    def _dep(user = Depends(get_current_user)) -> models.User:
        if user.role not in roles: raise HTTPException(403)
        return user
    return _dep
```

### 7.3 Router split (fixes S10; kills the 365-line `main.py`)
| Router | Endpoints |
|---|---|
| `auth.py` | `POST /auth/signup`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me` |
| `users.py` | `GET/PATCH /users/me` (goals, interests, level) |
| `chat.py` | `GET /chat/sessions`, `GET /chat/sessions/{id}`, `POST /chat/messages` |
| `content.py` | `POST /content/generate`, `GET /content`, `POST /content/{id}/publish` |
| `classroom.py` | classes, enrollment, assignments (new) |
| `progress.py` | `GET /progress/me`, mastery, attempts (new) |
| `agents.py` | streaming tutor endpoint (SSE) |

Every handler: validate → call a **service** → return a **schema**. No business logic in the router.

### 7.4 Migrations (fixes S11)
- Add **Alembic**; `alembic revision --autogenerate`; remove `create_all` from import time.
- CI gate: `alembic upgrade head` must succeed on a fresh DB.
- Provide `sqlite → postgres` guidance and move prod to Postgres (+ `pgvector` if we add RAG).

### 7.5 Error handling (fixes S4)
- Global exception handlers returning RFC-7807-style problem JSON.
- **Never** swallow exceptions as `status:"success"`. Return proper 4xx/5xx codes.
- Wrap LLM calls with explicit timeout + single retry + circuit-breaker logging.

### 7.6 Input validation (fixes S8)
- Pydantic v2 schemas for *every* body (no raw `dict`).
- Bounds on `chat_history` length, `prompt` length; strip/deny known injection markers in system-bound fields.
- Per-user rate limit on `/agents/*` and `/content/generate`.

### 7.7 Testing (fixes S14)
- `pytest` + `httpx.AsyncClient` + a test DB fixture.
- Priority tests: password hashing, JWT round-trip, **IDOR regression** (user A cannot read B), `normalize_agent_payload` matrix, grading correctness.

---

## 8. Frontend target design

### 8.1 Structure (fixes S12 and the 802-line dashboard)
```
apps/web/
  app/
    (marketing)/            # layout.tsx + page.tsx, about, privacy, terms
    (auth)/login|signup/    # centered layout
    (app)/
      layout.tsx            # authed shell: sidebar + header (server-checked session)
      dashboard/page.tsx
      studio/page.tsx       # teacher studio
      library|progress|profile/...
    api/                    # thin BFF only if needed (prefer direct /api/v1 via proxy)
  components/
    ui/                     # Button, Card, Badge, Input, Modal, Tabs (design system)
    chat/                   # ChatFeed, MessageBubble, QuizCard, Composer
    dashboard/              # HubTab, LibraryTab, ProgressTab, ProfileTab
    studio/                 # PromptForm, ReviewSandbox, PublishDialog
  lib/
    api.ts                  # typed fetch client (uses shared-types)
    query.ts                # TanStack Query provider + keys
    auth.ts                 # session helpers
  middleware.ts             # redirect unauthenticated → /login; role gate /studio
```

### 8.2 Concrete refactors
- **Break up `dashboard/page.tsx`** into the tab components above; keep a `<Tabs>` shell. Target < 120 lines per file.
- **Single API client** (`lib/api.ts`) — removes the hardcoded `http://localhost:8000` (S9) and the duplicated proxy (S10). Prefer: keep the `next.config.ts` rewrite for `/api/v1/*`, delete `app/api/hermes/generate/route.ts`.
- **Server-state via TanStack Query** — caching, retries, loading/error states standard; replaces scattered `fetch` + `useState`.
- **Real data everywhere** — replace mock arrays in Library/Progress/Hub with API queries.
- **Streaming chat** — consume SSE from `/agents/tutor`; keep optimistic user message + typing indicator.
- **Auth** — store tokens per `core/security` guidance; `middleware.ts` protects `(app)` routes; add logout.
- **Design system** — extract the repeated Tailwind card/badge/button patterns into `components/ui` to stop copy-paste drift.
- **a11y + SEO** — per-route `metadata`, focus states, `aria-*` on tabs/modals, `robots.ts`/`sitemap.ts`, error boundaries, loading skeletons.

### 8.3 Next.js 16 caution
`AGENTS.md` states this Next version has breaking changes vs. training data. **Before writing
frontend code, read the relevant guide in `node_modules/next/dist/docs/`.** Treat this as a
required step in every frontend task.

---

## 9. Agent platform target design (the actual "autonomous agents")

Replace the single prompt with a **verifiable multi-agent pipeline**.

```
   Teacher prompt
        │
        ▼
 ┌──────────────┐   spec    ┌──────────────────┐  draft   ┌───────────────┐
 │ Curriculum   ├──────────▶│ Content Generator ├─────────▶│ Quality/Verifier│
 │ Planner      │           │ (lesson/quiz/game)│          │ (CEFR + answer  │
 └──────────────┘           └──────────────────┘          │  checks, conf.) │
                                                          └───────┬─────────┘
                                       confidence ≥ threshold ────┘
                                                   │ yes → published (Module)
                                                   │ no  → auto-revise (1 retry) → teacher review
   Student turn
        │
        ▼
 ┌──────────────┐   context   ┌──────────────┐  graded   ┌──────────────────┐
 │ Tutor/Companion◀───────────│ Adaptive     ├──────────▶│ Mastery + Memory  │
 │ (SSE stream)  │            │ Assessor     │           │ (skills, level,   │
 └──────────────┘            └──────────────┘           │  weaknesses)      │
                                                          └──────────────────┘
```

**Implementation notes**
- **Structured output**: define Pydantic schemas per agent; use provider JSON-schema/tool-calling; validate on receipt; retry once on invalid.
- **Grading moves server-side** (fixes S7): store each attempt; return feedback + next difficulty, not the answer key.
- **Memory**: write `LearnerAgentMemory` (weakness, effective strategy) and a per-skill mastery vector on every graded interaction; feed both back into the Tutor prompt.
- **Adaptive difficulty**: deterministic policy over mastery (e.g., 2 correct in a row → level up; 2 wrong → scaffold) rather than hoping the LLM guesses.
- **RAG (phase 2)**: embed published Modules into `pgvector`; retrieve relevant items for the Tutor.
- **Observability**: log every agent step (prompt hash, model, latency, tokens, validation pass/fail) — essential for cost control and for the "research" claim.
- **Safety**: moderation pass on generated + user content; cost ceilings per user/day.

---

## 10. Phased delivery plan

Estimates assume ~1 focused engineer. Each phase ends **green** (app runs, CI passes).

### Phase 0 — Hygiene & guardrails (0.5–1 day)
- [ ] Add root `.gitignore` (`.env*`, `*.db`, `venv/`, `node_modules/`, `.next/`, `__pycache__/`).
- [ ] Add `.env.example` for both apps; **rotate** the exposed `AI_API_KEY` and `SECRET_KEY`.
- [ ] Delete stray zero-byte files: `asset-frontend/{cd,next,npm,asset-frontend@0.1.0}` and stray `app/package.json`/`app/package-lock.json`. *(confirm before deleting)*
- [ ] Add `backend/.gitignore`; `git init` the backend or fold into the monorepo.
- [ ] Add root `README.md` with setup/dev/run instructions.
- **Accept:** fresh clone + `npm i` + `uvicorn` runs; no secrets tracked.

### Phase 1 — Security & auth foundation (3–5 days) — *do this first*
- [ ] `core/config.py` typed settings; remove `get_dynamic_env` file parsing.
- [ ] JWT access+refresh, `core/security.py`, `core/deps.py` (`get_current_user`, `require_role`).
- [ ] Move all identity from path/body → token; add ownership checks (kills IDOR).
- [ ] Tighten CORS to an allow-list; secure/shorten `/health`; real error handlers (no swallowed exceptions).
- [ ] Login rate limiting; password policy; `/auth/me`, `/auth/logout`.
- [ ] IDOR + auth regression tests.
- **Accept:** user B gets 403/404 on user A's data; `/health` leaks nothing; login sets session; tests green.

### Phase 2 — Backend restructuring (5–7 days)
- [ ] Split `main.py` into routers + services + repositories; app factory.
- [ ] Split `models.py` + `schemas/`; delete dead `AgentMemory`; separate `core/db`.
- [ ] Alembic baseline; remove import-time `create_all`.
- [ ] Keep `normalize_agent_payload` but move it to `services/` and unit-test it.
- [ ] Version API under `/api/v1`.
- **Accept:** same feature set, richer structure; `alembic upgrade head` on empty DB; service unit tests.

### Phase 3 — Frontend restructuring (5–7 days)
- [ ] Route groups + authed `(app)/layout.tsx` + `middleware.ts` route protection.
- [ ] Typed `lib/api.ts` + TanStack Query; delete redundant proxy route; remove hardcoded localhost.
- [ ] Decompose `dashboard/page.tsx` into components (<120 lines each); extract `components/ui`.
- [ ] Replace mock Library/Progress/Hub data with API queries; add loading/error/empty states.
- [ ] Add logout, error boundaries, per-route metadata, sitemap/robots, a11y pass.
- [ ] **Read `node_modules/next/dist/docs/` before writing Next 16 code.**
- **Accept:** no direct-fetch-in-page; dashboard files are small; protected routes redirect; Lighthouse a11y ≥ 90.

### Phase 4 — Agent platform (2–3 weeks) — ✅ implemented
- [x] Orchestrator + Planner/Generator/Verifier agents with structured schemas + retries/timeouts.
- [x] Server-side grading + attempt persistence; remove answer key from client payloads.
- [x] Mastery model + `LearnerAgentMemory` write/read; adaptive difficulty policy.
- [x] SSE streaming tutor endpoint + frontend streaming UI.
- [x] Moderation + per-user cost ceilings; agent-step observability logs.
- **Accept:** teacher prompt → verified published Module in DB; student attempt → grading + mastery + level change, all persisted.

### Phase 5 — Classroom loop & real analytics (1–2 weeks) — ✅ implemented
- [x] `Class`, `Enrollment`, `Assignment` models + teacher UI to assign published Modules.
- [x] Student dashboard shows real assignments, XP/streak from events, mastery charts from data.
- [x] Teacher analytics: class mastery, item difficulty, at-risk students.
- **Accept:** end-to-end teacher→student→analytics loop with zero mock data. ✅

### Phase 6 — DevOps, DB & performance (1 week) — ✅ implemented
- [x] `docker-compose.yml` (postgres + redis + api + web); Dockerfiles.
- [x] GitHub Actions: lint, typecheck, pytest, `next build`, `alembic upgrade`.
- [x] Move prod DB to Postgres; Redis for cache/rate-limit (optional, in-process fallback).
- [x] Structured logging + request IDs; liveness/readiness health probes.
- **Accept:** CI green on PR; `docker compose up` boots the full stack; prod DB is Postgres.
  *(pgvector deferred with RAG to Phase 7.)*

### Phase 7 — Scale & polish (ongoing)
- [x] **7A** i18n foundation (**English + Persian/RTL**) and an accessibility pass.
- [x] **7B** Admin role tools, audit log, cost/usage dashboards.
- [x] **7C** Data-export / account-erasure endpoints (generic compliance baseline).
- [x] Cost dashboard (`/admin/usage`); load-test script (`scripts/loadtest.py`)
      and caching/scaling strategy (`docs/PERFORMANCE_AND_SCALING.md`). Read
      replicas are documented, not provisioned.

### Phase 8 — Self-improving agent: memory, skills & the daily loop (shipped)

> **Status:** 8A (memory & spaced repetition) and 8B (skill registry) shipped in
> earlier phases; this sweep completes the **first full pass of 8C
> (self-improvement loop)** and **8D (feedback capture)**. Open follow-ups:
> implicit feedback signals (retries/time-to-answer) and 8B's non-English
> generality case.

The Phase 4 agent works, but it is **closed**. Its capabilities live in hardcoded
regexes (`_QUIZ_INTENT`, `_GAME_INTENT`) plus fixed prompt strings, and its
"memory" is a **single row per learner** with one `weakness_identified` and one
`successful_strategy`. So today the agent cannot acquire a new skill, cannot grow
beyond English-learning activities, and does not get measurably better over time —
all of which we want.

Phase 8 makes it a system that **accumulates skill and improves itself** without
hand-editing code each time. Four pillars:

**8A - Memory & skill substrate (shipped)**
- `AgentMemory` (kind: *episodic | semantic | preference | error*; content,
  importance, source ref, created/last-used, use-count) supersedes the single
  `LearnerAgentMemory` row. Retrieval = recency × importance × relevance.
- Mastery upgrade: time-decay + spaced-repetition scheduling (`due_at`) so the
  agent knows **what to review today**, not just a running 0–100 score.
- Consolidation job rolls old episodes into stable facts → bounded memory.

**8B - Skill registry (shipped, English + exam skill set)**
- Declarative capability registry: `{name, subject, description, prompt,
  params-schema, handler}`. The orchestrator **routes to capabilities** instead of
  regexes; adding a skill = registering an entry, no orchestrator edits.

**8C - Self-improvement loop (shipped — first sweep)**
- **Versioned prompts.** `PromptVersion` rows render at request time
  (`iteration_service.render_prompt`); the in-code defaults
  (`DEFAULT_TEMPLATES` for `tutor.persona` / `tutor.rules`) stay the live v0
  fallback, so the registry is zero-config until a teacher saves a new version.
  Templates are slot-validated on create/activate (a missing `{name}` cannot
  ship), and activation is a reversible boolean flip.
- **Policy parameters.** One active `PolicyVersion` holds a small JSON blob —
  today per-skill `difficulty_bias` (clamped 0–50%) — that the chat router's
  directive builder folds into activity turns. History is kept; switching the
  active row instantly reverts.
- **Golden evals.** `EvalCase` (5 seeded scenarios: quiz request, chit-chat,
  writing help, memory-directed game, teacher assistance) run through the real
  orchestrator (`evals_service.run_evals`), scored by **deterministic checks**
  (turn completed, payload kind, topic substrings, per-kind gradeability).
  Optional LLM judge recorded but never gating. `EvalRun` history = a trend.
- **Reflection mining.** `improvement_service.reflect` folds three signals —
  global weak skills (avg < 50 with ≥ 5 attempts), repeated error memories
  (≥ 3/14 d), and 👎 waves (≥ 2/14 d) — into `ImprovementProposal` rows.
  *Safe* kinds (policy focus) auto-apply: a new clamped `PolicyVersion` goes
  live and the proposal is stamped `applied_automatically`. *Unsafe* kinds
  (prompt rewrites) require a human: the decide endpoint applies a
  teacher-authored template as a new activated `PromptVersion`, or rejects.
  Duplicate open proposals are deduped per kind/skill.
- UX: `/improvements` console (teacher/admin) — trend strip, proposals with
  evidence, eval trend, feedback counts, prompt registry with activate chips,
  policy history.

**8D - Feedback capture (shipped — explicit signals)**
- 👍 / 👎 from the learner chat bubble footer persist to `FeedbackEvent`
  (`POST /summary` roll-up for teachers; context carries session id + a short
  excerpt). Implicit signals (retries, time-to-answer) remain a follow-up.

Bounded by the existing per-user cost ceilings; no unbounded/recursive
self-modification. Latest sweep also delivered the **refresh-token httpOnly
cookie** (see `core/config.py`: `refresh_cookie_name`, `cookie_secure`),
`reading` + `listening` Content-Library module types, and regression tests in
`tests/test_phase15_*.py`.

---

## 11. Quick wins you can ship today

1. **Rotate the `AI_API_KEY`** and move `.env` out of the repo tree (highest ROI, minutes).
2. Lock down `POST /api/hermes/generate`'s `except` branch to return a real error status.
3. Trim `/health` to remove `key_preview` / base URL.
4. Replace Teacher Studio's `http://localhost:8000` with the proxied `/api/...` path.
5. Add the root `.gitignore` + `.env.example`.
6. Delete the stray empty files (`cd`, `next`, `npm`, `asset-frontend@0.1.0`).

---

## 12. Decisions I need from you

**Resolved:**

1. **Scope** — drive the whole roadmap (execute phase by phase).
2. **Deployment** — local dev now; deploy to a Linux VPS when ready.
3. **Database** — PostgreSQL for production, SQLite for local dev.
4. **Repo strategy** — single monorepo.

**Still open (will confirm as we reach the relevant phase):**

5. **LLM provider** — *resolved in practice for Phase 4:* the implementation is
   provider-agnostic via the OpenAI-compatible interface in `app/agents/llm.py`
   (`AI_BASE_URL` + `AI_MODEL_NAME`); the running dev config targets NVIDIA NIM
   (`nvidia/nemotron-3-super-120b-a12b`). Structured-JSON parsing is defensive, so
   switching to OpenAI/Anthropic-compatible endpoints needs no code change.
6. **Compliance** — any student-data regime (GDPR/KVKK/COPPA) to design for from day one?

---

*Prepared as an engineering + architecture review of the ASSET codebase. All file/line
references reflect the repository state at the time of writing.*

---

## 13. Phase 10 — UI design-system overhaul (complete, commit 19a5801)

**Token system (pps/web/app/globals.css).** @theme with *resolved* values
(ackground, surface, surface-2, border, foreground, muted, brand, brand-ink,
accent, accent-ink, success, warning, danger, glass, {brand,accent,success,
warning,danger}-soft), overridden per theme in an unlayered .dark block.
Rule learned the hard way: @theme inline + ar() silently drops opacity
modifiers, while static values bake the light value into both themes — so
**never alpha-modify a semantic token whose value differs per theme**; use
dedicated tokens instead (glass for sticky headers, *-soft for tints).
rand/ccent are theme-invariant, so g-brand/10 etc. are safe.

**Primitives.** ui/: Avatar (+initialsOf), IconTile (6 tones),
LevelBadge, ProgressBar (+accent tone), Ring (SVG gauge, gradient stroke),
SectionHeading, Segmented<T>, Skeleton; Badge gained ccent tone.
Single source of truth for proficiency copy: lib/levels.ts.

**Shells.** layout/AppShell.tsx unifies teacher-studio/classroom/admin/
about/terms/privacy (role-gated nav, theme + locale controls, account chip).
The landing page is deliberately dark-locked via a .dark wrapper drawing from
the same tokens; every other page supports light/dark via the sset_theme
cookie and the in-app toggle.

**Verified:** 	sc clean; ESLint clean (2 pre-existing warnings); all 10
routes 200; browser-verified dashboard hub/library/companion/progress/profile/
settings, studio, classroom, admin and login in both themes; level-card
switching updates the tutor-voice panel; no console errors.

**Follow-ups (new keys translated, en + fa).** Remaining: formal assessment
types; notifications; implicit feedback signals for 8D; 8B's non-English
generality case. _Completed in the Phase 15 sweep: refresh token → httpOnly
cookie (single-flight silent refresh + retry in `lib/api.ts`), content-library
media types (`reading` via the LLM pipeline, `listening` curated deterministically
from the verified LibriVox catalog), and the 8C/8D self-improvement loop
(versioned prompts, policy bias, golden evals, reflection with safe
auto-application, 👍/👎 capture, `/improvements` console)._
