# ASSET — Phase 9C-3: Real Builder Implementation

**Date:** 2026-12-20 · **Branch:** `feature/phase-9c3-real-builder` (local worktree off
`976fe72`; **not pushed, not deployed, no infrastructure provisioned**)
**Inputs:** 9A architecture, 9B-0 infrastructure assessment, 9C-1 foundation, 9C-2
experiment results (incl. 9C-2A addendum).

## Outcome

The real builder pipeline now exists behind the 9C-1 contracts: a Render
**SandboxExecutor** adapter (implemented against the documented SDK, **disabled by
default and fail-closed**), a bounded LLM **agent tool-loop** with native tool calling
and a validated JSON fallback, artifact storage, queued-job **cancellation**, and the
`enable_thinking` alignment. **MockExecutor remains the default**; the sandbox executor
cannot run until both gates clear (E1 live verification pending the owner's payment
method; E2 owner probe pending). Nothing here has executed a real sandbox or a real
provider tool call — all verification is deterministic simulation (fake SDK client,
scripted provider), exactly as the phase boundaries require.

---

## 1. What was implemented

### 1.1 SandboxExecutor (`app/services/builder/sandbox_executor.py`)
- Implements the 9C-1 `BuildExecutor` Protocol via the Render Python SDK (lazy import;
  missing SDK ⇒ `builder_unavailable`, fail closed — no new hard dependency).
- Lifecycle: create (1c-2g, 900s runtime / 300s idle timeouts, **allow-list egress to
  `registry.npmjs.org` only** — never allow-all) → upload file set → `npm ci
  --ignore-scripts` → `npm run build` → smoke (`dist/index.html` + JS asset) →
  download `dist/` → tar.gz artifact → `terminate()` in `finally` (runtime timeout is
  the backstop). SDK/provider exceptions are wrapped as `builder_unavailable`;
  step failures map to `dependency_install_failed` / `build_failed` / `smoke_failed`.
- `publish_preview()` returns a logical `preview://projects/{id}/versions/{n}` ref —
  **never** a sandbox port URL (those are unauthenticated; §4).
- Factory gating (`executor.py:get_executor`): `"sandbox"` requires
  `STUDIO_BUILDER_SANDBOX_ENABLED=true` in addition to
  `STUDIO_BUILDER_EXECUTOR=sandbox`; default remains `"mock"`.

### 1.2 Agent (`app/services/builder/agent.py`)
- Bounded loop (≤8 steps, ≤3 builds, ≤60k tokens, ≤2 malformed responses) over tools:
  `list_files`, `read_file`, `write_file`, `edit_file` (exact-unique replace),
  `delete_file` (protected files refused), `run_build`, `finish` (refused until a
  build passes).
- **Native tool calling first** (OpenAI-style `tools` via the existing
  `_chat_completions` model-failover path, `enable_thinking=false` extra body);
  any transport/tool-shape failure switches the loop to **validated JSON-envelope
  mode** (`extract_json`); malformed arguments/results are counted and bounded.
- Unrelated files are preserved byte-for-byte (edits are surgical; tests assert it).
  The agent's verified build is reused by the service when the final file set is
  unchanged (manifest-hash match), avoiding duplicate identical builds.
- Thinking alignment: `config.llm_extra_body` now emits the documented
  `enable_thinking` knob (was `thinking`); the one enforcing test updated. Both
  deployed environments are NVIDIA-hosted Nemotron-family endpoints where
  `enable_thinking` is the documented spelling (9C-2 §7.2).

### 1.3 Build pipeline & cancellation
- `execute_app_job` gains agent injection (`agent=` param; settings-selectable
  `llm` vs default `stub`). Agent errors map into the existing taxonomy
  (`build_failed`, `provider_invalid_response`, `builder_unavailable`) with no
  version persisted — false-success prevention preserved from 9C-1.
- **Cancellation (new):** `POST /studio/jobs/{job_id}/cancel` cancels **queued**
  jobs via status CAS (event `status:cancelled` + `done`, `active_key` cleared);
  running/terminal jobs return 409 (documented design limit — executor terminate
  for running builds is follow-up work). Cancelled jobs can never be claimed.
- Recovery unchanged: crash-after-commit idempotency by `builder:{job_id}:` keys.

### 1.4 Storage & preview contracts
- `ArtifactStore` protocol + `LocalDirArtifactStore` (content-addressed, atomic
  write; S3/R2 later behind the same protocol). Service stores artifact bytes on
  success before referencing them from the version row. Source snapshots remain
  Postgres blobs (9C-1). Preview stays a logical ref — separate-origin hosting
  with signed URLs is the next phase; no sandbox URL is ever exposed.

## 2. Changed files

| File | Change |
|---|---|
| `app/core/config.py` | `enable_thinking` alignment; `studio_builder_agent`, `studio_builder_sandbox_enabled`, `studio_builder_artifact_dir` settings |
| `app/services/builder/sandbox_executor.py` | **New** — Render Sandbox adapter |
| `app/services/builder/agent.py` | **New** — bounded tool-loop agent (native + JSON fallback) |
| `app/services/builder/storage.py` | **New** — artifact store protocol + local-dir impl |
| `app/services/builder/service.py` | Agent injection/selection, final-build reuse, artifact persistence |
| `app/services/builder/executor.py` | Factory sandbox branch + double gate; `artifact_bytes` on outcome |
| `app/services/builder/types.py` | `artifact_bytes` on `BuildOutcome` |
| `app/services/studio_job_service.py` | `cancel_job` (queued-only CAS) |
| `app/api/v1/routers/studio.py` | `POST /jobs/{job_id}/cancel` |
| `tests/test_llm_json_retry.py` | Expectation updated to `enable_thinking` |
| `tests/test_studio_builder_foundation.py` | Scan refined: sandbox SDK `exec` allowed only in the adapter |
| `tests/test_studio_builder_real.py` | **New** — 12 tests (below) |

## 3. Tests & verification

- **New (`test_studio_builder_real.py`, 12 tests):** sandbox lifecycle success against a
  fake SDK client (asserts allow-list policy args, plan, terminate-on-success/failure,
  artifact), sandbox gate fails closed when disabled / constructs when enabled,
  preview ref never contains a port URL; agent create+build+finish preserving unrelated
  files, repair-after-build-failure loop, step-cap termination, bounded malformed
  responses, native→JSON fallback; service-level agent failure (no version) and success
  (version + stored artifact bytes); artifact store round-trip/dedup; queued cancel +
  claim-after-cancel denial + running/terminal 409s.
- **Regression subset:** builder foundation + real + generation + reliability + jobs +
  requirement flow/requirements + projects + deletion + failure classification +
  agent intelligence + llm failover/retry — **exit 0** (141+ collected incl. new files;
  pre-existing PG-gated skips only). Companion code paths untouched.
- **Lint:** clean on all new/changed files (pre-existing findings in untouched router
  code left as-is).

## 4. Security boundaries (verified by construction + tests)

- Default executor is still **mock**; sandbox requires two explicit settings and still
  fails closed on any provider/SDK error. No code path executes generated code in the
  API process (source scan test enforces this for the local primitives; the sandbox
  adapter's only exec is the remote client's).
- Sandbox creation always sets the registry-only HTTPS allowlist; there is no code path
  that creates an allow-all sandbox. Sandbox holds no ASSET secrets/DB route (beta has
  no private networking — 9C-2 §3).
- Preview refs are logical (`preview://…`); unauthenticated sandbox port URLs are
  never returned.
- Cancellation cannot resurrect or mutate terminal jobs (CAS + claim checks, tested).

## 5. Limitations & remaining gates

1. **Real sandbox execution remains unverified live** — blocked on the owner's Render
   payment method (9C-2 §1.3/§7.1). The adapter is written against the documented SDK
   and unit-tested against a fake client; first live run is an E1 rerun, not a deploy.
2. **Agent live quality unmeasured** — E2 owner probe still outstanding; token/latency
   budgets in the loop are conservative defaults to tune with probe data.
3. **Running-job cancellation** not implemented (queued-only); executor-terminate
   wiring for in-flight builds is follow-up.
4. **Preview hosting** (separate origin, signed URLs, CSP) and **object storage**
   remain unimplemented — contracts only.
5. **No frontend changes** (workspace Code tab/iframe preview is next phase).

## 6. Next steps (9C-4, separately gated)

Enable sandbox on staging after E1 live pass → owner E2 probe → agent quality/tuning
pass → artifact object store + preview origin → running-job cancellation → builder
UI (Code tab, iframe preview, stop button) → production promotion only via the
established gate discipline (staging-verified SHA + explicit authorization).

---

**Evidence:** branch `feature/phase-9c3-real-builder` commits on top of `976fe72`
(local only, unpushed); test runs quoted in §3; sandbox adapter written strictly
against `render.com/docs/sandboxes*` fetched 2026-12-20; agent transport reuses
`llm._chat_completions` failover path. No sandbox provisioned, no provider called,
no production system touched.
