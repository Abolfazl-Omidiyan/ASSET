# Phase 9A — ASSET AI Studio Transformation: Application-Building Architecture

**Status:** Architecture proposal + proof-of-concept plan. No platform code was rewritten,
no production deployment was made, and no existing data was touched to produce this document.
Conscious spike validation (local only, outside the repo) is reported in §11.

**Reference researched:** Official Google AI Studio Build mode documentation,
<https://ai.google.dev/gemini-api/docs/aistudio-build-mode> (fetched 2026-12-19).
Only documented behaviour is used below; Google's proprietary agent internals are not
assumed or reproduced.

---

## 0. Executive summary

Today ASSET AI Studio is a **structured-artifact generator**: the provider emits one JSON
artifact (quiz/game/flashcard/…) that ASSET validates against a per-type schema and renders
with ASSET's own React components. Phase 8H proved that pipeline can work end-to-end, but it
also proved its ceiling: the April→December history of this project is dominated by
schema-conformance failures between a free-form provider and rigid artifact contracts
(e.g. the typed-game V2 failures fixed in Phase 8H).

Phase 9A proposes evolving Studio into a **builder**: the agent creates real React/TypeScript
source files for a project, a separate isolated builder service installs pinned dependencies,
builds the app, and serves the resulting static bundle in a sandboxed live preview.
Conversational follow-ups become file edits; every successful build is a restorable version.
Educational app families (games, flashcards, quizzes, exams, grammar, reading, listening,
lessons) become **prompt-level specialisation on one engine**, not separate generation
pipelines — the agent is given CEFR/vocabulary/mechanics knowledge, and the output is always
"a small web app", built and verified the same way.

Recommended first step is deliberately narrow:

- **Frontend-only generated apps** (Vite + React + TypeScript static builds). No generated
  server code in v1 — educational interactive apps are client-side; server-side generation
  is a later, separately-gated phase.
- **A separate Builder service** (new Render service from this repo, no DB credentials, no AI
  keys) executes builds in ephemeral, resource-limited workspaces. The trusted API process
  **never executes generated code or build scripts**.
- **Additive data model**: new `kind=app` projects and app-version tables alongside the
  existing artifact tables. Existing projects, versions, published content, AI Companion,
  and the current renderer are preserved untouched.
- **Small auditable agent tool set** (read/write/edit files, list, install-allowlisted,
  build, read build log) with a bounded repair loop, reusing the existing durable
  job/SSE infrastructure from Phases 4A–8H.

A local spike (§11) built the exact Phase 9A PoC request as a real Vite app: clean install,
`tsc` + `vite build` in ~3.5s, 69KB-gzip bundle, statically serveable. The mechanics are
sound; the open questions are provider tool-use reliability and cold-build latency on
Render, which §10 turns into explicit experiments.

---

## 1. Google AI Studio Build mode — documented capability map

Source: official docs page above. "Documented" = stated on that page (or the linked
full-stack/deploy pages it references). Anything about Google's internal agent harness,
sandboxing technology, or scheduling is **not documented** and is excluded.

| Capability | Documented behaviour | ASSET today | ASSET gap |
|---|---|---|---|
| Prompt-to-app generation | Natural-language prompt (text or speech) generates a complete app; "I'm Feeling Lucky" idea prompt; remix from gallery; import from GitHub | Prompt generates **one structured artifact JSON**, validated per-type, rendered by ASSET components | Real source files; multi-file projects |
| Web app stack | React frontend by default; **Node.js server-side runtime** for secure API calls, DB connections, npm usage | Next.js 16 web (fixed app) + FastAPI (fixed API); generated content is data, not code | Generated-app runtime (frontend v1; server deferred) |
| Android apps | Kotlin/Jetpack Compose, browser emulator preview, ADB, Play Store internal testing | — | Out of scope for ASSET (education web) |
| Agent context | "Antigravity Agent" maintains project context: previous prompts + file states; multi-file management; dependency propagation; "verified execution" | Conversation = chat history + `RequirementState` JSON; no file awareness (there are no files) | File manifest + contents as agent context |
| Code visibility/editing | Code tab shows generated files; direct live edits in browser | Structure view = read-only `<pre>` JSON; no editor component exists | File tree + viewer/editor UI |
| Iterative editing | Chat panel modifications; **annotation mode** (highlight UI element, describe change) | Follow-up chat → artifact regeneration/revision via structured ops | File-edit operations; annotation mode is a later phase |
| Packages | Agent auto-identifies and installs npm packages; user can request specific packages | Fixed dependency set of the host apps | Controlled install (allowlist + lockfile) in builder |
| Secrets | Secrets panel; keys injected **server-side only**, never in client code; Gemini key auto-provisioned for apps using Gemini | Env-var secrets for the platform itself; generated artifacts have no secrets surface | Per-app secrets deferred with server runtime; v1 apps get **no** secrets at all |
| Realtime/multiplayer, Firebase, Workspace APIs | Server runtime enables multiplayer; Firebase Auth/Firestore auto-provisioned; Google Workspace OAuth handled automatically | Accounts/auth are ASSET's own; no per-generated-app backend | Deferred; ASSET tool APIs are the long-term equivalent (§5.4) |
| Persistence | Apps persist in AI Studio; projects page | Projects/versions persist in PostgreSQL (artifact JSON per version) | Source files + build artifacts persistence |
| Version history / restore | Implied by project persistence + GitHub sync (two-way, conflict dialog with side-by-side diff) | Version list/restore exists for artifacts (restore creates a new version) | App versions = file-set snapshots + built artifacts |
| GitHub sync/export | Two-way sync (push with AI commit messages, pull external changes, conflict-resolution dialog); ZIP download | None for generated content | Phase ≥3; PoC exports ZIP at most |
| Sharing/deployment | Private by default; share links (view or edit); publish to **Cloud Run** with key in server env; custom domains on paid projects | Publish mints `share_token` → `/public/activities/{token}` rendered by ASSET | Publish built bundle on preview origin |
| Runtime permissions | Apps declare `requestFramePermissions` in `metadata.json` for mic/camera/egress-sensitive APIs; user acknowledgement required | Artifact renderer runs in-app; permissions governed by ASSET pages | Iframe permission policy design (§5.5) |
| Policy/safety | Apps auto-reviewed for policy violations; appeals process | Local denylist moderation on prompts/payloads | Generated-code review: build verification + moderation of sources (§6) |
| Limitations (documented) | Starter Tier caps (10 published apps, 1 instance, scale-to-zero), no Firebase Storage/Secret Manager on Starter, limited auth providers; shared-app 403 troubleshooting | Render free-tier single-container reality (§2) | Own cost/latency budget (§8) |

**Takeaway:** Google's documented product is "prompt → real multi-file full-stack app →
live preview → iterate in chat or code → share/deploy". ASSET already has the durable
job/SSE/version/ownership substrate such a builder needs; it lacks exactly four things:
**project files, a builder/execution environment, a served real-app preview, and file-editing
agent tools.**

---

## 2. Current ASSET architecture (audited 2026-12-19)

### 2.1 Current architecture diagram

```
┌──────────────────────────── Render (single grafted container per service) ───────────────────────────┐
│  STAGING (asset-staging, branch=master, autoDeploy=no)   PROD (ASSET, branch=feature…, autoDeploy=yes)│
│                                                                                                        │
│  Next.js 16 web (standalone, :10000 public) ──rewrites──▶ FastAPI (:8000 internal)                     │
│        │  /ai-studio, /ai-studio/[id]                       │  routers: studio, content, companion…    │
│        │  ArtifactRenderer (hard-coded if/else dispatch)    │                                          │
│        │   ├─ Flashcards / LegacyGame / GameV2+renderers    │  services: studio_generation_service     │
│        │   ├─ quiz/exam static lists                        │            studio_job_service (durable)  │
│        │   └─ mini_app/lesson fallthrough (<pre> JSON)      │            content/version/publication   │
│        │                                                    │  agents: llm (OpenAI-compat, retries),   │
│        │  fetch-SSE client (resume ×4, Last-Event-ID)       │          orchestrator→planner→generator  │
│        │                                                    │          →verifier, moderation (local)   │
└────────┼────────────────────────────────────────────────────┼──────────────────────────────────────────┘
         │                                            PostgreSQL (Neon prod / asset-staging-db)
         └─ SSE: POST /studio/projects/{id}/stream → durable StudioJob → events (seq) → preview_ready
```

Deployment facts that constrain the design (verified in repo + Render API):
- Root `Dockerfile` builds **one container**: Next standalone + Python API grafted together,
  process user `asset` (UID 1000), started by `docker/start.sh`. The same image pattern serves
  staging and production as separate Render web services with separate databases.
- Render free-tier-style hosting: **no Docker-in-Docker / privileged containers**, services
  sleep when idle. Per-project containers and a Kubernetes-style pool are not available on
  this hosting; a *separate service* is the isolation unit we actually have.
- `docker-compose.yml` (local) runs Postgres 16 + Redis + separate api/web containers — the
  closest existing analogue for a multi-service topology.
- CI (`.github/workflows/ci.yml`): API pytest on Postgres 16 + Alembic `upgrade head`/`check`;
  web lint/typecheck/vitest/Playwright/build; three Docker image builds. Any new service must
  plug into these jobs.

### 2.2 Component-by-component audit

| Component | Reality today | Builder verdict |
|---|---|---|
| `apps/api/app/agents/llm.py` | OpenAI-compatible `complete`/`complete_json`/`stream`, bounded retries, `Retry-After`, model failover, `provider_error_code` | **Reuse.** Add JSON-mode "tool call" envelopes (Experiment E1 decides native tools vs JSON emulation per provider/model). |
| `providers.py` | Plain `OpenAI` client factory; three logical providers (Companion/Studio/Shared multimodal) via settings | **Reuse unchanged** (Phase 8H constraint). Builder uses the Studio text provider. |
| `orchestrator/planner/generator/verifier` | Fixed pipeline: plan → generate payload → verify vs artifact schema → repair-once | **Replace for `kind=app`** with builder agent (§5.2). Keep for `kind=artifact`. Verifier concept (build + smoke checks) carries over; schema verifier does not. |
| `requirements.py` (`RequirementState`) | Deterministic accumulation of type/level/words/count/mechanics; clarification policy; fingerprints driving generate/revise/confirm | **Reuse and extend**: it is exactly the "don't re-ask, preserve requirements" memory the builder agent needs, plus an app-spec section (files/features) in a later phase. |
| `moderation.py` | Local whole-word denylist; checked on prompt + payload text | **Reuse**, extended to generated source text (cheap, deterministic first line). |
| `studio_generation_service.process_message` | Synchronous-once generation returning `StudioGenerationResult`; structured error taxonomy (Phase 8H); moderation/verification return paths; version-presence guards | **Keep for artifact kind.** Builder gets its own service (`studio_builder_service`) sharing `_safe_error`, classification, and versioning patterns. |
| `studio_job_service` | Durable DB jobs: idempotent create (project-row lock), claim/lease/heartbeat, monotonic events, reconcile-after-crash, SSE replay, terminal immutability | **Reuse as-is** — this is the builder's execution substrate. New event types only (`plan`, `files`, `build`, `preview_ready`, `error`, `done`). Job types: `app_create`, `app_edit`. |
| `StudioProject` model | `owner_id`, nullable `content_module_id` (unique), `chat_session_id` (unique), `requirements_json`, status | **Extend additively**: `kind` (`artifact` default) + `current_app_version_id` (nullable FK). No existing column changes. |
| `ContentModule` / `ContentModuleVersion` | Module + immutable artifact-JSON versions; `current_version_id`, `published_version_id`, `share_token`; restore = create new version | **Untouched.** App versions are a parallel table (§5.6) with the same semantics (restore appends a new version). |
| Artifact schemas (`schemas/game.py` V2 etc.) + `publication_snapshot` | Strict per-type validation; learner-safe projection strips `evaluation` | **Kept for artifact kind.** For apps, validation = TypeScript compile + Vite build + content checks on sources (§5.3). |
| Frontend `ArtifactRenderer` | Hard-coded dispatch; `GameV2` + 4 mechanic renderers; quiz/exam static in Studio; lesson/reading fall through to JSON dump; **no code editor anywhere** (no Monaco/CodeMirror) | **Kept for artifact kind.** For apps, preview becomes an `<iframe>` to the preview origin; a Code tab (file tree + viewer, editor in P2) is new work (§5.5). StudioWorkspace's Rendered/Structure toggle becomes Rendered/Code. |
| Studio SSE client (`lib/api.ts`) | fetch-stream parser, 35s watchdog, resume ×4 with `Last-Event-ID`, recovery via `GET events`, reload-reconnect via `jobs/active` + localStorage cursor | **Reuse unchanged.** Builder events flow through the same handlers (`onEvent` generic path exists). |
| Publishing | `POST /content/{id}/publish` → `share_token` → `/public/activities/{token}` (learner page, server-graded) | **Parallel path for apps**: publish marks an app version publishable; bundle served under preview origin + share token (§5.5). Existing published content untouched. |
| Auth/ownership | JWT bearer; owner-or-admin checks in routers/services; project-row locking in job creation | **Reuse.** Builder endpoints follow the same `_job_or_404`-style ownership checks. |
| AI Companion / image / voice | Separate provider paths, unchanged | **Untouched.** |
| Execution surface | **Zero** `subprocess`/`os.system` in `apps/api/app` — the API has never executed code | Builder execution lives in a **new service**; API gains no exec surface (§5.4, §6). |

### 2.3 Migration map (what changes, in what order)

| Step | Change | Compatibility |
|---|---|---|
| M1 | Additive schema: `studio_projects.kind`, `studio_projects.current_app_version_id`; new tables `studio_app_versions`, `studio_app_files` (§5.6) | Existing rows default `kind='artifact'`; zero backfill risk; Alembic reversible |
| M2 | Builder service skeleton (health, build-job intake, artifact store) — no agent yet | New Render service; prod/staging web+api untouched |
| M3 | Builder agent create-flow behind `kind=app` branch in job execution | Artifact flow byte-identical for existing projects |
| M4 | Frontend: Code tab + iframe preview for `kind=app`; project picker badges | Artifact UI paths unchanged |
| M5 | Publish-for-apps + share token on preview origin | Existing share tokens unaffected |
| M6 | (Later) "Convert artifact project to app" — generate equivalent Vite app from an existing artifact as seed files | Opt-in per project; originals never mutated |
| M7 | (Later, gated) Server-side generated code / per-app tool APIs | Explicit future phase; not in PoC |

Rollback at every step: M1 migrations are additive with downgrades; M2–M5 are new code paths
guarded by `kind`; disabling the builder feature flag returns Studio to artifact-only behaviour.

---

## 3. Target architecture

### 3.1 Target diagram

```
                              ┌──────────────────────────── ASSET platform (trusted) ───────────────────────────┐
                              │  Next.js web ──▶ FastAPI ──▶ PostgreSQL                                       │
                              │   /ai-studio        │            ├─ studio_projects (kind, requirements)      │
                              │   ├─ Chat (SSE)     │            ├─ studio_jobs/events (durable, reused)      │
                              │   ├─ Code tab       │            ├─ content_* (artifact kind, unchanged)      │
                              │   └─ Preview tab ───┼── iframe │            └─ studio_app_versions/files (new)│
                              └─────────────────────┼──────────┴─────────────────────────────────────────────────┘
                                                    │ 1. enqueue job (signed payload: files manifest + ops)
                                                    │ 2. builder pulls / API pushes (short-lived token, mTLS-less PoC: shared secret header)
                                                    ▼
                              ┌──────────────── Builder service (UNTRUSTED execution, no DB/AI secrets) ────────┐
                              │  Intake API ─▶ Job queue (in-service) ─▶ ephemeral workspace per job          │
                              │    ├─ materialise files from template + ops                                     │
                              │    ├─ npm ci (pinned template lockfile; registry-only egress; --ignore-scripts) │
                              │    ├─ tsc -b && vite build  (CPU/mem/time caps, unprivileged user)              │
                              │    ├─ smoke check: dist/index.html + assets resolve                             │
                              │    └─ upload dist tarball → artifact store; return build report (logs, sizes)   │
                              └───────────────────────────────┬──────────────────────────────────────────────────┘
                                                              │ artifact_key (content-addressed)
                              ┌───────────────────────────────▼──────────────── Preview origin ──────────────────┐
                              │  Static server (in API service or tiny static service) serving dist bundles      │
                              │  https://preview…/p/{projectId}/v{version}/  (signed URLs, owner-gated)         │
                              │  https://preview…/s/{shareToken}/             (published, learner-gated)         │
                              │  Sandboxed iframe in Studio; CSP default-src 'self'; no ASSET cookies here       │
                              └──────────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Design principles

1. **One engine, educational specialisation by prompt/context, not by pipeline.** No per-family
   generators. A "vocabulary pack" (CEFR levels, word lists, definition style, mechanics
   vocabulary, scoring/timer/feedback patterns, accessibility/mobile rules) is injected into
   the builder agent's system context (§5.1) — replacing today's per-type schemas and
   8 playable-game specs as *generation contracts*. Game catalogue knowledge (80 games) becomes
   promptable guidance: the agent picks mechanics, the build verifies only that it's a working app.
2. **Built = verified.** "Complete" may only be claimed after `tsc` + `vite build` pass and the
   smoke check passes (extending Phase 8H's no-false-success rule to builds). Build errors feed
   the bounded repair loop with **field-level** diagnostics (the Phase 8H D10 lesson).
3. **The trusted process never executes generated code.** Builds run only in the Builder service;
   previews run only in a sandboxed iframe on a separate origin. If the Builder is compromised,
   the blast radius is one ephemeral workspace: it holds no database URI, no AI key, no user tokens.
4. **Additive everything.** New tables/columns/kinds; artifact pipeline, renderer, publishing,
   Companion byte-identical until an explicit migration step (M6) says otherwise.

---

## 4. Google capability comparison (summary)

Full table in §1. Positioning vs Google Build mode for ASSET:

- **Same:** prompt→app, multi-file context, chat iteration, live preview, version history,
  share/publish, secrets-never-in-client (v1: generated apps get no secrets surface at all).
- **Deliberately narrower in v1:** no generated server runtime, no Firebase-equivalents, no
  GitHub two-way sync, no annotation mode, no Android. Each is a named later phase (§9), not
  an oversight — ASSET's users are teachers making classroom interactives, which are
  client-side by nature.
- **ASSET-specific advantage to keep:** the educational domain layer (CEFR, word lists,
  mechanics catalogue, learner-safe grading) that Google doesn't have. In the builder this
  becomes agent context + optional ASSET-provided runtime libraries (e.g. a tiny
  `@asset/edu-ui` component pack pinned in the template), not schemas the output must fit.

---

## 5. Detailed design

### 5.1 Conversational project agent (new `app/agents/builder/`)

Reuses `llm.complete_json` (Studio provider), `RequirementState`, moderation, and the durable
job layer. New modules:

- **`agent.py`** — turn loop: `(project context) → decide intent → emit tool ops → execute → verify → reply`.
  Intent classification (create / modify / debug / explain) reuses `decide_action`'s philosophy:
  deterministic where possible (fingerprint unchanged + small edit ⇒ edit-files path, never
  regenerate), LLM only for content.
- **Context assembly per turn:** requirement state, file manifest (`path → hash`, sizes),
  *contents of files the agent is about to edit* (read via tools, not dumped wholesale),
  last build report, last N chat messages (`ChatHistory` rows — already persisted).
  Token discipline: manifest always; file bodies on demand through `read_file`. (Experiment E3
  measures whether full-corpus context fits provider limits for typical class apps; cap and
  summarise if needed.)
- **Educational context block** (`edu_context.py`): CEFR descriptors A1–C2, the pinned
  vocabulary/mechanics guidance (successor to today's `generation_guidance` + game catalogue),
  accessibility/mobile rules, and the template's component conventions. This replaces eight
  artifact schemas as the behavioural contract — the *build* is the contract now.
- **Clarification policy unchanged**: `RequirementState.is_ready()` gate (one focused question,
  defaults after two rounds) applies before first creation; follow-ups never re-ask settled
  requirements (the Phase 8C fix carries over verbatim conceptually).

### 5.2 Planning & engineering loop

```
turn → plan (files to create/edit, deps from allowlist) → ops[]
     → Builder: materialise → npm ci (template lock) → tsc+vite build → smoke check
     → success ⇒ persist version (manifest+artifact), emit preview_ready
     → failure ⇒ field-level log excerpt → agent repair (≤3 rounds, edits only)
     → still failing ⇒ durable job error (classified taxonomy) with build-log reference;
                        previous version (if any) stays current — never a broken "success"
```

Task progress is surfaced as job events (`plan`, `files`, `build` with stage payloads), so the
existing SSE client shows live stages without frontend protocol changes.

### 5.3 Real project filesystem & template

- **Stack choice: Vite + React + TypeScript** for *generated* apps (main ASSET web stays Next.js).
  Rationale: generated educational apps are static interactive pages — no SSR/SEO/routing needed;
  Vite builds are fast (spike: 0.75s build step, §11), output is a portable static bundle, and the
  template is small. Next.js per generated app would need a Node server per app — exactly the
  hosting problem §5.4 avoids.
- **Golden template** in-repo (`builder-workspace/template/`, versioned like code): `package.json`
  (react, react-dom pinned; dev: vite, typescript, @vitejs/plugin-react, @types/*), committed
  `package-lock.json`, `vite.config.ts` (base-path aware, no plugins beyond react), `tsconfig*`,
  `index.html`, `src/main.tsx`, `src/App.tsx` (placeholder), `src/index.css`, `public/`.
- **Agent-writable surface:** `src/**`, `index.html`, `public/**`, and `package.json` *dependencies
  subset only* (allowlist §5.7). Lockfile is regenerated by the Builder on install, never hand-written
  by the agent. Everything else is template-owned and read-only to the agent.
- **File caps** (enforced at intake + in DB): max ~60 files/project, 256KB/file, 2MB/project
  source (PoC numbers; tune in E3). Paths validated (no `..`, no absolute, allowlisted extensions):
  `.ts .tsx .js .jsx .css .json .html .svg .md .txt` (+ png/jpg later if media generation lands).

### 5.4 Isolated execution — recommended architecture

**Decision: separate Builder service + ephemeral workspaces + static preview origin.**
Rejected alternatives are evaluated in §5.4.3.

#### 5.4.1 Builder service (`apps/builder/`, new)

- Own Docker image (Node 22 slim, mirroring the web-builder stage pattern), own Render service
  (`asset-builder` staging/production pair, same branch discipline as today).
- **Credentials: none.** No `DATABASE_URL`, no `AI_API_KEY`, no `SECRET_KEY`. Intake auth = a
  rotating shared bearer token (Render env-group secret shared only with the API), plus
  per-job HMAC over the payload with a 10-minute expiry.
- Job flow: `POST /jobs` {job_id, base_manifest, ops[], template_version} → queue (in-process,
  bounded) → worker: fresh workspace dir → copy template → apply ops → `npm ci --ignore-scripts`
  (egress: `registry.npmjs.org` only, enforced by egress proxy config at service level;
  in PoC, documented as network-policy-by-construction since Render has no per-service firewall —
  see risk R3) → `npm run build` under `timeout 120s`, `ulimit` CPU/mem, unprivileged user,
  workspace on tmpfs/ephemeral disk → smoke check → tar.gz dist → upload to artifact store →
  `POST` result callback (or poll) with build report {status, duration, sizes, log tail, errors[]}.
- Workspace deleted after upload (success *and* failure). No workspace survives a job.

#### 5.4.2 Artifact store & preview serving

- PoC: artifacts stored on the API service's filesystem volume keyed by content hash
  (`sha256(dist.tar.gz)`), registered in `studio_app_versions.artifact_key`. (Render disks are
  per-service ephemeral on free tiers — PoC staging is fine; production must move to object
  storage: S3/R2-compatible, §8. The key abstraction makes this a storage swap, not a redesign.)
- Preview origin: a dedicated hostname/path on the Builder/static service —
  `…/p/{projectId}/v{n}/` (owner preview, signed URL: HMAC(project, version, owner, exp≤1h),
  verified by the static server) and `…/s/{shareToken}/` (published). Separate origin from
  `assetaihub.ir` ⇒ generated JS **cannot** read ASSET cookies/localStorage/tokens.
- Iframe: `sandbox="allow-scripts allow-modals"` (deliberately **no** `allow-same-origin`),
  `referrerpolicy="no-referrer"`, CSP served on preview responses:
  `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; connect-src 'none'; font-src 'self' data:; frame-ancestors <ASSET origins>`.
  `connect-src 'none'` in v1: generated apps make **no** network calls (no exfiltration, no
  surprise API spend). Runtime errors → `window.onerror`/`unhandledrejection` inside the app
  template's `main.tsx` → `postMessage` to parent (origin-checked) → Studio "Preview errors" panel.
- Fullscreen: `allowfullscreen` + the existing CSS-toggle fullscreen in StudioWorkspace (no new
  Permissions-Policy grants in v1: no mic/camera/geolocation in generated apps).

#### 5.4.3 Alternatives considered

| Option | Security | Cost/latency on Render | Verdict |
|---|---|---|---|
| Build subprocess inside API container | Generated build scripts run beside DB creds/AI keys; one compromised build = platform compromise | Cheapest (no new service) | **Rejected** — violates principle 3; also the Phase 8H lesson: never let untrusted work share fate with trusted state |
| Per-project long-running containers | Strong isolation | Impossible on this hosting (no Docker-in-Docker; free services sleep; N services = N× cost/latency) | Rejected for v1; revisit if generated server apps land |
| **Pooled Builder service, ephemeral workspaces (chosen)** | No secrets/DB in builder; egress + resource caps; workspace destroyed per job | One extra service (~starter instance when beyond free); builds are seconds (spike) so queue depth stays tiny | **Chosen** |
| Browser-side build (WebContainers-type) | Code never touches servers | Heavy client cost, licensing/support risk, poor fit for teacher devices | Rejected |
| Hosted sandbox APIs (third-party) | Vendor-dependent | Unknown fit/cost; data-residency questions for school content | Revisit only if self-hosted builder proves too slow (E2) |

### 5.5 Live preview UX (frontend changes, `kind=app` only)

- `StudioWorkspace`: preview mode union `Rendered | Structure` becomes `Rendered | Code | Structure`
  (Structure remains for artifact kind). Code tab: file tree (from manifest endpoint) + read-only
  viewer in P1 (Monaco via CDN is **rejected** — offline/CSP/supply-chain; use a small in-repo
  syntax-highlighted `<pre>` or bundle Monaco from npm in P2 if editing lands). Editor (P2) reuses
  the same tree; saves go through the job pipeline, never direct-to-preview.
- Rendered tab for apps: sandboxed `<iframe>` (above) + loading/building/error states driven by
  existing job events (`build` stage payloads), Refresh = re-request signed URL (busts iframe src),
  Fullscreen = existing CSS overlay hosting the iframe, viewport toggle = fixed-width wrapper
  (390px) — client-side only, no builder involvement.
- Preview recovery after browser refresh: existing `jobs/active` + `Last-Event-ID` machinery —
  if a build job is running, Studio reconnects and the iframe mounts when `preview_ready` arrives.
  If idle, signed URL is minted fresh on load. No new client protocol.

### 5.6 Persistence design (additive migration)

```sql
-- studio_projects (existing) + columns:
kind                  VARCHAR(16) NOT NULL DEFAULT 'artifact'   -- 'artifact' | 'app'
current_app_version_id INT NULL REFERENCES studio_app_versions(id)

-- new: studio_app_versions (one per successful creation/edit/restore of an app)
id, project_id FK→studio_projects, version_number INT (unique per project),
manifest_json TEXT  -- {path: {sha256, size}} for every source file in this version
template_version VARCHAR(32),
artifact_key VARCHAR(128) NULL  -- content hash of dist.tar.gz; NULL until build succeeds
build_status VARCHAR(16)        -- 'succeeded' (only persisted terminal state; failures live on the job)
build_log TEXT NULL             -- capped tail (64KB) of the successful build; full log on job events
description VARCHAR(500), created_by FK, created_at
UNIQUE(project_id, version_number)

-- new: studio_app_files (deduplicated source blobs by content hash, shared across versions/projects of same owner)
content_hash VARCHAR(64) PRIMARY KEY,  -- sha256(content)
owner_id FK (for cleanup/GC scoping),
content TEXT (utf8; binary assets later ⇒ BYTEA/object store), size_bytes INT, created_at
```

- A version's file set = manifest ⋈ blobs. Restore = create a new version row copying the old
  manifest (same pattern as artifact restore; the built artifact for that manifest is rebuilt or
  reused by hash — `artifact_key` dedupes builds of identical manifests).
- Conversation context: existing `ChatHistory` + `requirements_json` (extended with an `app_spec`
  section: chosen template version, feature list, last build summary). No new chat storage.
- Publish state: `studio_app_versions` gains `is_published` via a `published_app_version_id` on
  the project + `share_token` (mirroring content modules), minted by the existing publish flow
  pattern. Published bundle served from preview origin; unpublish = delete token.
- GC: orphan blobs/artifact keys older than N days with no referencing manifest — background job,
  P3+. PoC: manual cleanup only.

### 5.7 Agent tool set (small, auditable, allowlisted)

Tools are JSON envelopes executed by the Builder service (never by the API process):

| Tool | Semantics | Guardrails |
|---|---|---|
| `list_files` | manifest paths+sizes | read-only |
| `read_file(path)` | content (≤64KB) | path allowlist, project-scoped |
| `write_files({path: content})` | create/overwrite (≤20 files/op) | writable surface only (§5.3), size caps |
| `apply_patch(path, unified_diff)` | fuzzy-apply with line context | reject if context mismatch (returns diff error to agent) |
| `set_dependencies({name: version})` | subset of `package.json` deps | **allowlist** (react/react-dom pinned by template; later: framer-motion, lucide-react) — anything else ⇒ tool error, not a warning |
| `run_build` | `npm ci` (only if deps/manifest changed) + `tsc -b && vite build` + smoke check | caps §5.4.1; returns structured errors (file:line:col + message) |
| `read_build_log(tail)` | last N lines of current/last build | capped |

Explicitly **not** in v1: arbitrary shell, `npm install <anything>`, dev-server processes,
database tools, network-fetch tools. The agent loop (§5.2) may call `run_build` ≤3 repair rounds
per user turn; exceeding it ends the job with the classified error taxonomy (new code:
`build_failed` — user message includes the first compiler error, always actionable).

Provider tool-calling: the Studio provider is OpenAI-compatible; native `tools` support depends
on the configured model (Experiment E1). Fallback = JSON-mode envelopes parsed by
`complete_json` (same pattern as today's structured generation). The tool *protocol* is ours
either way; only the transport differs.

### 5.8 Educational specialisation (families on one engine)

All eight families are the same pipeline with different `edu_context` emphasis + template
components. The template ships a small, optional `@asset/edu` local component pack (in-template,
not an npm dep): `QuizCard`, `FlashCardDeck`, `MatchBoard`, `Timer`, `ScoreBar`, `ResultScreen`,
`FeedbackToast` — plain React components the agent composes. This replaces today's per-type
renderers *for new apps* while the old renderer keeps serving existing artifacts.

| Family | Builder expression | Verification beyond build |
|---|---|---|
| Interactive games | Compose MatchBoard/ordering/timer components; mechanics guidance from catalogue | build + smoke |
| Flashcards | FlashCardDeck with flip/prev-next | build + smoke |
| Quizzes/exams | QuizCard lists, scoring, results; item counts from requirements | build + smoke + (P2) content check: rendered question count = pinned count via headless DOM probe |
| Grammar activities | Choice/text-entry components, explanations | build |
| Reading comprehension | Passage + question components | build |
| Listening activities | `<audio>` element + questions (media assets are user/template-supplied in v1; TTS generation is the existing SharedMultimodal path — later) | build |
| Lessons/exercises | Composed sections per objectives | build |

CEFR/vocabulary/objective handling (§4 of the brief) lives in `RequirementState` (already
proven in Phase 8H staging acceptance) + the edu context block. Nothing educational is
hard-coded as a schema anymore; accuracy is checked where it matters — pinned words/counts
are verifiable in sources (the PoC acceptance greps the built sources for exactly the five words).

---

## 6. Security threat model

| # | Threat | Vector | Mitigation (v1) | Residual |
|---|---|---|---|---|
| T1 | Malicious/compromised build executes in trusted process | `package.json` scripts, postinstall, vite config injection | Builds only in Builder service (no secrets/DB/AI keys); template-owned config read-only; `npm ci --ignore-scripts`; deps allowlist | Builder compromise ⇒ ephemeral workspace only; API unaffected |
| T2 | Preview JS attacks Studio origin (token theft, session riding) | Generated app JS in iframe | Separate preview origin; sandbox w/o `allow-same-origin`; no ASSET cookies on preview origin; signed expiring URLs; CSP `connect-src 'none'` | Parent must origin-check `postMessage` (template + Studio code review) |
| T3 | Network egress from build (exfiltration, crypto-mining pools, SSRF to metadata) | Malicious dep postinstall / build script | `--ignore-scripts`; deps allowlist + template lockfile; documented residual: Render has no per-service egress firewall ⇒ **compute-time egress is a known PoC residual** (R3); production hardening = egress-proxy sidecar or move builder to a host with egress policy (E2) | Medium in PoC; gate for production |
| T4 | Resource exhaustion (fork bombs, huge builds, infinite loops in build) | Agent/user-generated pathological projects | CPU/mem/time caps, workspace size caps, queue concurrency 2, per-user in-flight build limit (=1, existing job uniqueness), job timeouts | Builder saturation ⇒ queue delay, jobs fail classified |
| T5 | Cross-tenant data access | Project B reads project A files | Owner checks on every file/version endpoint (existing pattern); builder receives only the job's manifest; preview URLs signed per owner+project | Standard IDOR discipline + tests |
| T6 | Supply-chain poisoning | Compromised npm package version | Pinned template lockfile; allowlist; `npm audit` summary stored per build; no agent-chosen versions beyond allowlist | Registry compromise residual (industry-standard) |
| T7 | Prompt injection via user text → agent writes harmful app | Jailbroken generation | Existing moderation on input + generated sources (denylist) at turn intake; preview origin isolation limits blast radius; published apps get the same moderation pass (§5.1) | Denylist is weak (known); production needs classifier moderation — tracked, not hidden |
| T8 | Secrets in generated apps | Agent hard-codes a key it saw in context | Agent context never contains platform secrets; v1 apps have no secret channel at all; source scan rejects `sk-…`/`Bearer …` patterns at intake | Low |
| T9 | Preview URL sharing leaks private project | Stolen signed URL | 1h expiry, owner-bound signature; published shares use revocable `share_token` distinct from preview tokens | Accepted (same as today's share tokens) |

---

## 7. Proof of concept (smallest meaningful slice)

**Goal:** one exact request (§7 of brief) → real Vite app → build → live preview → one
conversational edit → preview updates → versions restore. Everything not needed for that
loop is out (no publish, no editor, no server code, no GitHub).

### 7.1 PoC components (in order)

1. **Template** `builder-workspace/template/` in repo (from §5.3; validated by spike §11).
2. **Migration** M1 (§5.6) + `kind` branch in job creation.
3. **Builder service skeleton** (`apps/builder/`): intake, one worker, `npm ci` + build + smoke,
   artifact upload to API-visible store, build report. Health endpoint + CI docker job.
4. **Builder agent v0** (`app/agents/builder/`): create-flow only — plan → `write_files` → `run_build`
   → ≤3 repairs → persist version. No `apply_patch` yet (follow-up edit = rewrite affected files
   wholesale; patch tool is P2 polish).
5. **Preview serving**: static dist route on preview origin (PoC: path on the builder service
   itself behind the API-issued signed URL — builder already has the files; production splits
   this per §5.4.2). Studio iframe swap for `kind=app`.
6. **Code tab (read-only)**: file tree + highlighted source from existing manifest endpoints.

### 7.2 PoC acceptance criteria (all must hold on staging)

1. Exact §7 request submitted in Studio creates a `kind=app` project; job events show
   `plan → files → build → preview_ready → done`; **no clarification question**.
2. Source files exist in DB + Code tab (`src/App.tsx` etc.); the five pinned words appear
   **exactly** in sources and built bundle; definitions are short/clear (human eyeball in report).
3. Builder log shows clean `npm ci` + `tsc` + `vite build`; dist artifact persisted
   (`artifact_key` non-null) **before** any success event (Phase 8H rule).
4. Live preview iframe renders the actual built app; matching interaction works with instant
   feedback, score, progress; results screen + replay button work (browser-driven, like Phase 8H §4).
5. Follow-up message ("Make the definitions shorter and add sounds…") edits existing files:
   new app version v2, manifest diff shows only touched files, preview updates without project reset.
6. Browser refresh mid/post-build preserves project + preview (existing reconnect machinery).
7. Restore v1 from version history → new v3 == v1 manifest; preview serves v1 content.
8. Failure drills: (a) agent forced to emit broken TS ⇒ job ends `build_failed` with compiler
   excerpt, previous version (if any) still current, no success event; (b) Builder down ⇒ job
   fails classified `provider_unavailable`-style (new `builder_unavailable`), project intact.
9. Security spot-checks: preview origin sends sandbox+CSP headers; iframe has no
   `allow-same-origin`; built bundle contains no ASSET hostnames/tokens; Builder env has no DB/AI secrets.

Explicitly **not** PoC acceptance: publishing apps, server code, dependency freedom beyond
allowlist, GitHub sync, annotation mode, multi-user editing.

---

## 8. Cost & operational implications

- **New service cost:** one always-cheap Builder instance. On Render free tier it sleeps ⇒
  first-build latency after idle (E2 measures). Recommend Starter for staging/prod builder
  once P1 lands; web/api hosting unchanged.
- **Build cost:** spike-measured warm build ≈3.5s wall (install from cache dominates cold).
  At classroom scale (tens of builds/day initially) compute is negligible; queue concurrency 2
  suffices. Per-user caps reuse existing job uniqueness.
- **Storage:** ~70KB gzip typical bundle (spike) + sources (~10–50KB/version). Object storage
  at scale is cents; PoC filesystem volume is fine for staging.
- **Provider token cost:** multi-file generation costs more than one artifact JSON (est. 3–10×
  per creation turn; edits cheaper with patch/read discipline). Mitigation: education templates
  keep apps small; context assembly avoids dumping whole projects every turn. No metering change
  in PoC (existing usage observability applies).
- **Ops burden:** one more service to deploy/monitor (health endpoint + CI docker job mirror
  existing patterns); builder logs capped into job events. No new vendor in PoC.

---

## 9. Incremental implementation phases

| Phase | Scope | Exit gate |
|---|---|---|
| **9B — Builder skeleton** | Template, M1 migration, Builder service (intake/build/smoke/store), signed preview serving, no agent (manual job via API test) | §7.2 #3 mechanics proven on staging with a hand-made template project |
| **9C — Agent create-flow** | Builder agent v0 (create only), edu context, Code tab (read-only), iframe preview | §7.2 #1–#4 |
| **9D — Conversational edits** | `apply_patch`, repair loop hardening, failure drills | §7.2 #5, #8 |
| **9E — Versions/restore + publish apps** | Restore-to-preview parity, publish/share for apps, GC basics | §7.2 #6–#7, #9 |
| **9F — Hardening** | Editor in Code tab, egress policy enforcement (E2 outcome), classifier moderation upgrade (T7), cold-start/cache tuning (E5) | Production-readiness review |
| **9G+ — Expansion (gated)** | Artifact→app conversion (M6), ZIP export/GitHub sync, annotation mode, per-app tool APIs → generated server code | Separate phase briefs; each needs its own threat review |

Each phase: staging-first (master→staging deploy), production promotion only via the existing
feature-branch discipline, Alembic reversibility, suites green (backend PG + web + Playwright + docker).

---

## 10. Experiments & benchmarks required before/within 9B–9C

| # | Question | Method | Decides |
|---|---|---|---|
| E1 | Does the configured Studio provider reliably support native tool-calling, or must tools be JSON-mode envelopes? | Smoke suite: 20 tool-call turns across create/edit/repair on staging provider | Tool transport (§5.7) |
| E2 | Cold/warm build latency + egress options on Render (free vs Starter) | Deploy skeleton builder; time 10 cold/warm builds; evaluate egress-proxy sidecar cost | Hosting tier; T3 residual acceptance |
| E3 | Multi-file generation success rate + token cost for the 8 families | Benchmark prompts (2/family) through agent v0; measure build-pass rate, rounds-to-green, tokens | Context caps (§5.1), edu context adequacy, pricing expectations |
| E4 | Iframe sandbox + `postMessage` error reporting across Chrome/Safari/Firefox | Template `main.tsx` error bridge + Studio listener; manual + Playwright checks | Preview error panel design |
| E5 | npm install strategy: full `npm ci` per job vs shared pnpm store/cache volume | Time both on builder staging instance | Build latency budget (spike warm-cache numbers are optimistic) |

---

## 11. Spike evidence (local, 2026-12-19, outside repo)

A throwaway Vite `react-ts` app implementing the exact PoC request (five words, definitions,
matching, feedback, score, progress, results + replay) was scaffolded in Temp and built:

- `npm install`: ~19s (warm cache after one interrupted attempt; cold-cache cost is E5's question).
- `npm run build` (`tsc -b && vite build`): **exit 0 in 3.5s wall** (Vite step 752ms).
- Output: `dist/assets/index-*.js` **220.75KB (69.15KB gzip)**, CSS 2.41KB — React dominates;
  app code is noise. Artifact storage per version is trivially cheap.
- Static serving verified: `index.html` 200, JS asset 200, bundle contains all five words,
  definitions, "Trip words", "Replay", "Score" strings.
- Note: Vite 8's rolldown native binding must be installed cleanly (an interrupted install
  produced a missing-binding failure) — builder images must install from lockfile in one
  uninterrupted step, which the Dockerfile pattern already does.

This validates **build mechanics only**. It does not validate agent generation quality (E1/E3),
Render cold behaviour (E2), or install caching (E5) — those are the named experiments above.

---

## 12. Migration, rollback & preservation guarantees

- **Existing data:** `content_modules`, `content_module_versions`, chat history, users,
  published share tokens — untouched by M1–M5. Existing Studio projects keep `kind='artifact'`
  and every current behaviour (renderer, versions, publish, public learner grading).
- **Migration:** single additive Alembic revision (columns with defaults + two new tables),
  downgrade drops only the new objects. Staging-first per existing runbook; production
  migration only with the (separate, authorised) promotion.
- **Rollback:** feature-flag `STUDIO_BUILDER_ENABLED=false` ⇒ `kind=app` creation refused,
  artifact flow unaffected; Builder service can be stopped without API impact (jobs fail
  classified `builder_unavailable`); app versions remain readable history even if disabled.
- **No provider/credential changes** in any phase; Builder holds only its intake token.
  **No production deployment in Phase 9A** (and none implied by 9B until its own gate).

## 13. Risks & open decisions

| # | Risk / decision | Impact | Handling |
|---|---|---|---|
| R1 | Provider can't reliably emit multi-file TS that compiles (Phase 8H D10 pattern at larger scale) | Builder becomes a repair-loop treadmill | E3 benchmark before committing to timelines; bounded repairs + honest `build_failed`; template components shrink the generated surface |
| R2 | Render free-tier sleep ⇒ first-build latency unacceptable for classroom use | UX failure at the exact "wow" moment | E2; Starter instance line item in §8 |
| R3 | No egress firewall on Render ⇒ build-time network is policy-by-construction only (T3) | Malicious dep could phone home during install | Accept for PoC/staging with `--ignore-scripts` + allowlist; production gate = egress proxy or host change (E2) |
| R4 | Object storage not yet provisioned (Render disk is ephemeral) | Artifact loss on redeploy in prod | PoC staging-only filesystem; S3/R2 adoption is a 9E production gate, keyed by `artifact_key` from day one |
| R5 | Two preview paradigms (renderer vs iframe) confuse teachers | UX regression perception | Kind badge in picker; artifact projects look identical to today; apps get Code tab as the differentiator |
| R6 | Generated-code quality/safety variance (inappropriate content beyond denylist) | Trust/safety exposure on publish | T7 mitigations; publish gates on apps deferred to 9E with classifier moderation |
| R7 | Scope creep into server-side generation | Repeats platform-rewrite failure mode | §9 phase gates; server code is explicitly 9G+ with its own brief |

## 14. Acceptance principle (restated)

The PoC is accepted only when a teacher can type the §7 request into ASSET Studio and watch a
**real, built, running application** appear in the preview — then change it by conversation and
see the same app evolve, with every step's files inspectable and every version restorable.
Structured error messages and schema-valid JSON (Phase 8H's wins) are necessary but, per the
brief, not sufficient. That is the line 9B–9E are written against.
