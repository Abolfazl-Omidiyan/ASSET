# ASSET — Phase 9C-1: Builder Foundation

**Date:** 2026-12-20 · **Branch:** `feature/phase-9c1-builder-foundation` (local worktree
off `github/master` `b868f2f`; **not pushed, not deployed**)
**Inputs:** 9A architecture, 9B-0 infrastructure assessment, M0 handover, 9B-5B release.

## Outcome

The first builder foundation is implemented inside the existing ASSET architecture:
additive app-project model, provider-neutral executor interface with a deterministic
mock executor, durable-job/SSE integration reusing the Phase 4A substrate, version
snapshots with restore, and false-success prevention by construction. Existing artifact
generation/rendering/publishing and AI Companion are untouched (Companion code paths
unchanged; verified by the full Studio/agent regression subset staying green).

**The mock executor does not run real applications.** It never executes generated code
anywhere — it writes files to a temp workspace, simulates install/build/smoke with
content rules, and produces a deterministic synthetic artifact. Real sandboxed execution
is 9C-2 (Render Sandboxes per 9B-0 §7, gated on experiment E2).

---

## 1. Architecture decisions

| Decision | Choice | Rationale |
|---|---|---|
| Project kind | `studio_projects.kind` = `artifact` (default) \| `app`, additive column | Existing projects/flows byte-identical; builder is opt-in per project |
| Version model | `studio_app_versions` (manifest + artifact_key + build log/status) mirroring `ContentModuleVersion` semantics; restore appends a new version | Proven pattern; history immutable; false-success guard = row created only after successful build, in the same commit as the current-pointer move |
| File storage | `studio_app_file_blobs`: content-addressed by sha256, owner-scoped rows, deduped across versions/projects of the same owner | Manifest = `{path: {sha256,size}}` is the version contract; identical contents stored once |
| Executor abstraction | `BuildExecutor` Protocol (workspace/upload/install/build/smoke/collect/publish/terminate) with shared `BaseExecutor.execute()` orchestration | Provider-neutral: mock now, Render Sandboxes in 9C-2, external workers later — service layer unchanged |
| Executor selection | `STUDIO_BUILDER_EXECUTOR` env (`mock` default); unknown/sandbox kinds **fail closed** with `builder_unavailable` | No silent fallback to in-process execution — ever |
| Job integration | New job types `app_create`/`app_edit` on the existing durable pipeline (leases, heartbeat, replay, terminal immutability); events: `plan`, `files`, `build`, `preview_ready`, `delta`, `error`, `done` | SSE/client machinery reused; stale-edit guard mirrors artifact `stale_revision` |
| Crash recovery | Idempotency by description key `builder:{job_id}:…` checked at execute-start and in `_reconcile_before_execution` | A crash after version-commit but before job-finish replays to success without rebuilding/duplicating |
| Agent | **Stub agent only** (deterministic template + App.tsx edit) | Real LLM tool-loop is 9C-2; foundation proves lifecycle/contracts without provider variance |
| Preview | `publish_preview()` returns an executor-scoped ref (`mock://…` for mock) | Real separate-origin preview serving is 9C-2; interface fixed now |
| Cancellation | **Design only this phase:** cancel = mark job (new endpoint later) + terminate executor workspace; terminal jobs immutable (tested). No cancel endpoint shipped | Avoids half-built surface; invariant tested now, endpoint in 9C-2 |

## 2. Changed files (branch-local, unpushed)

| File | Change |
|---|---|
| `apps/api/app/models/studio_app.py` | **New** — `StudioAppVersion`, `StudioAppFileBlob` |
| `apps/api/app/models/studio_project.py` | `kind`, `current_app_version_id` (use_alter FK) |
| `apps/api/alembic/versions/o1b2c3d4e5f6_studio_app_projects.py` | **New** additive migration (reversible; verified upgrade→downgrade→upgrade + `alembic check` clean on SQLite) |
| `apps/api/app/db/base.py` | Register `studio_app` models |
| `apps/api/app/core/config.py` | `studio_builder_enabled`, `studio_builder_executor` settings |
| `apps/api/app/schemas/studio.py` | `kind` on create/out; `StudioAppVersionOut`, `StudioAppFileOut`; `files`/`build` stream events |
| `apps/api/app/services/studio_project_service.py` | `kind=app` creation (rejects linked module); app-version cleanup on project delete |
| `apps/api/app/services/builder/__init__.py` | **New** — package exports |
| `apps/api/app/services/builder/types.py` | **New** — contracts, manifest, path/size validation, error codes |
| `apps/api/app/services/builder/executor.py` | **New** — `BuildExecutor` protocol, `BaseExecutor` orchestration, fail-closed factory |
| `apps/api/app/services/builder/mock_executor.py` | **New** — deterministic mock (temp workspace, simulated install/build/smoke, deterministic artifact) |
| `apps/api/app/services/builder/service.py` | **New** — stub agent, `execute_app_job`, list/get/restore versions & files |
| `apps/api/app/services/studio_job_service.py` | `app_create`/`app_edit` creation branching; app dispatch in `_execute_job`; app crash-reconcile |
| `apps/api/app/api/v1/routers/studio.py` | `GET …/app/versions`, `GET …/app/versions/{id}/files/{path}`, `POST …/app/versions/{id}/restore` |
| `apps/api/tests/test_studio_builder_foundation.py` | **New** — 11 tests (§3) |

No frontend changes this phase (workspace UI for `kind=app` is 9C-2 scope);
`apps/web/AGENTS.md` untouched.

## 3. Tests & verification

New: `tests/test_studio_builder_foundation.py` — **11/11 pass**, covering:
kind defaults + app/module rejection; create-job → version 1 persisted + preview event;
build failure (`BUILD_FAIL`) → failed job, `build_failed`, **zero versions, pointer
unmoved, no preview_ready** (false-success prevention); edit → v2 with v1 manifest/content
preserved; restore appends v3 copying v1 manifest (409 on restoring current); cross-user
isolation (404s + manifest content isolation); terminal job cannot be reclaimed or
finished-over (cancellation-design invariant); path-traversal/type validation;
source scan proving builder package contains no execution primitives;
mock determinism (identical artifact keys); project deletion removes app versions.

Regression (same run): Studio/agent subset — builder + generation + reliability + jobs +
requirement-flow + requirements + projects + deletion + failure-classification +
agent-intelligence + llm-failover/json-retry = **141 collected, exit 0**
(pre-existing PG-gated skips only). Alembic: single head `o1b2c3d4e5f6`,
upgrade/downgrade/upgrade round-trip clean, `alembic check` clean (one metadata drift —
redundant PK index — found and fixed during verification). Ruff clean on all new files
(pre-existing findings in untouched router/base code left as-is).

## 4. Limitations (explicit)

1. **Mock executor only.** No real `npm ci`/`tsc`/`vite build` runs anywhere; build
   success is simulated from content rules. Nothing generated is executed — in the API
   process or anywhere else. Real execution = 9C-2 (Render Sandboxes, gated on E2).
2. **Stub agent.** File contents come from a fixed template + the user's text embedded
   in `App.tsx`; there is no LLM planning, tool-calling, or repair loop yet (9C-2, E1/E3).
3. **No artifact byte storage.** Only `artifact_key` (sha256 of the deterministic mock
   bundle) is persisted; real dist storage (object store) is 9C-2 work (§4 of 9B-0).
4. **No preview serving.** `publish_preview` returns a mock ref; separate-origin signed
   preview hosting is 9C-2.
5. **No cancel endpoint** (design + terminal-immutability invariant only).
6. **Frontend unchanged:** `kind=app` projects are creatable/readable via API but the
   workspace UI still renders them through the artifact path (empty preview) until 9C-2.
7. Blob GC, binary assets, dependency editing, and patch operations are designed-for
   (contracts in `types.py`) but not implemented.

## 5. Next steps (9C-2, separately gated)

1. **E2 spike:** Render Sandbox create/exec/network-allowlist/file-transfer + timings
   (replaces §8 estimates in 9B-0) — gate for the real executor.
2. `SandboxExecutor` implementing the same Protocol (custom template image, registry-only
   install egress, snapshot-cached `node_modules`), wired via `STUDIO_BUILDER_EXECUTOR=sandbox`.
3. Real agent tool-loop (E1 transport decision) replacing the stub; bounded repair loop.
4. Object storage for artifacts + separate-origin preview with signed URLs and CSP.
5. Workspace UI: Code tab (read-only first), iframe preview, cancel endpoint.
6. Push this branch → PR → CI (incl. Postgres Alembic) as the integration gate;
   **no production migration/deploy without the separate authorizations** already
   established (Neon answers, staging-first).
