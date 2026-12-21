# ASSET — Phase 9C-3A: Independent Review & Integration Readiness

**Date:** 2026-12-20 · **Branch under review:** `feature/phase-9c3-real-builder` @ `4971d38`
(+ review fixes below, committed locally; **not pushed**)
**Classification:** PASS · FAIL · BLOCKED · UNKNOWN
**Scope:** Review/test only. No push, PR, merge, deploy, provisioning, or production/
staging change. Three clear defects found and fixed on the branch (documented §4);
no other code changed.

## Verdict: **GO for pushing the branch and opening a PR** (integration to `master`
via the normal PR/CI gate; sandbox execution stays disabled by default)

---

## 1. Ancestry & change inventory (VERIFIED)
- Branch = 2 commits on `b868f2f` (= current `github/master` tip):
  `976fe72` (9C-1 foundation) → `4971d38` (9C-3 real pipeline) → review fixes (this pass).
- Merge-base with `github/master` = `b868f2f`; `git merge-tree --write-tree` exits 0 —
  **fast-forwardable, zero conflicts** (PASS).
- Total branch diff vs `b868f2f`: 22 files (16 api incl. 1 migration + 11 new builder/test
  files, 2 docs, config/schema/router/job touches) + this review. **Zero** files under
  `apps/web/`, zero in Companion paths (`orchestrator.py`, `routers/chat.py`,
  `chat_service.py`) — verified by name-only diff (PASS, §6).
- `cd26eef` vs this branch: orthogonal (web UI vs backend builder) — no overlap.

## 2. Security review of new Builder components (PASS with fixes in §4)

| Component | Findings | Class |
|---|---|---|
| `sandbox_executor.py` | Egress allowlist is hardcoded registry-only at creation; no allow-all path exists in code. Exec commands are fixed literals (no user-input interpolation). `terminate` best-effort with runtime-timeout backstop. Residual: create-with-wait timeout can orphan a starting sandbox until its 900s runtime timeout (bounded, noted) | PASS |
| `executor.py` factory | Double gate verified live: defaults `mock` + `sandbox_enabled=False`; unknown kinds fail closed (settings printed this pass) | PASS |
| `agent.py` | Tool surface is dict-only (no FS/exec); path validation enforced at build/persist; edit requires exact-unique match; protected deletes refused; caps on steps/builds/tokens/malformed. Residual: token budget relies on provider-reported usage (0 if absent) — PARTIAL, noted | PASS (1 PARTIAL note) |
| `service.py` | Version+pointer single-commit after successful build; blobs deduped by hash. **Defect F1 found & fixed (§4)** | PASS after fix |
| `storage.py` | Keys are internal sha256 hex; `get` only called with internal keys. Local-dir store is staging-grade only (object store later) | PASS |
| Router endpoints | Owner-scoped via `get_project` (404 for non-owner, same as artifact routes) | PASS |

## 3. Sandbox gates, isolation, cancellation, idempotency, version integrity (VERIFIED by tests)
- Both gates default disabled (settings introspected this pass: `mock` / `False` / agent `stub`).
- Ownership: cross-user 404s + manifest isolation tested (9C-1 suite, still green).
- Cancellation: queued-only CAS; claim-after-cancel denied; running/terminal 409 — tested.
- Idempotency: job-key dedupe (pre-existing) + builder `_already_built` recovery tested.
- Version integrity: immutable manifests, restore appends, failed builds create nothing — tested.
- Migration: single additive revision `o1b2c3d4e5f6`; upgrade→downgrade→upgrade round-trip
  and `alembic check` clean (9C-1, unchanged by 9C-3 — no model/migration edits in 9C-3
  except the index metadata fix already landed with 9C-1 verification). Rollback = the
  migration's downgrade (drops only new objects) + revert commits; not run against any
  shared database in this review.

## 4. Defects found & fixed this pass (documented, minimal)

| # | Defect | Fix | Test |
|---|---|---|---|
| F1 | `get_app_file` rejected blobs owned by another user, but blobs dedupe globally by hash → identical-content files 404 for the second owner while `_load_version_files` read them fine (inconsistent) | Removed owner check in `get_app_file` — sha256 equality proves identical bytes (service.py, comment added) | `test_cross_owner_identical_blob_is_readable_by_second_owner` PASS |
| F2 | Crash-recovery path called `get_executor()` unguarded — if the executor became unavailable between build and recovery, recovery raised instead of returning the built version | Try executor publish, fall back to logical `preview://…` ref on `BuilderError` | `test_recovery_preview_survives_executor_unavailable` PASS |
| F3 | Agent token accounting lumped prompt+completion into `prompt_tokens` | Split accumulators; budget check unchanged (on total) | `test_agent_token_accounting_splits_prompt_and_completion` PASS |

Also refined (9C-1 suite): the no-execution source scan now permits the sandbox
adapter's remote `exec` method while still forbidding local execution primitives
everywhere — the scan's intent (nothing executes in the API process) is preserved.

## 5. Tests & checks run this pass (VERIFIED)
- New builder suites (foundation + real): **28 collected, exit 0** (incl. 3 fix regressions above)
- **Full backend suite: 570 collected, exit 0** (SQLite; pre-existing PG-gated skips only)
- Ruff: clean on all new/changed files (pre-existing findings in untouched router/base code unchanged)
- Alembic: unchanged since 9C-1 verification (single head, round-trip + check clean then)

## 6. Compatibility (VERIFIED)
- **Studio artifacts:** untouched code paths; generation/projects/deletion/classification
  suites green in the full run. `kind` defaults to `artifact`; existing rows unaffected
  (server default in migration).
- **Companion:** no chat/orchestrator files changed. The one shared-path change is
  `chat_template_kwargs.thinking` → `enable_thinking` in `llm_extra_body` (documented
  knob for the deployed NVIDIA model family; `test_llm_json_retry` updated and green).
- **Frontend:** zero files changed.

## 7. PR description & integration plan (ready to execute on authorization)

**PR title:** `feat(studio): Phase 9C builder foundation + real pipeline (mock default, sandbox disabled)`

**Body outline:**
- Summary: additive `kind=app` projects, executor Protocol + mock, sandbox adapter
  (disabled), bounded agent loop, queued cancellation, artifact store; 9C-1→9C-3 chain.
- Safety: mock remains default; sandbox double-gated off pending E1-live/E2 gates;
  no migrations beyond the additive 9C-1 revision; no frontend changes.
- Tests: 28 builder tests; full backend 570 collected exit 0; alembic check clean.
- Review-this-PR notes: F1–F3 review fixes; token-budget reliance on provider usage.

**Exact integration sequence:**
1. Push `feature/phase-9c3-real-builder` → open PR vs `master`.
2. CI must be green: API (PG pytest + `alembic upgrade head` + `alembic check`),
   Web, Docker. **Stop on any red.**
3. Merge with true merge commit (no squash/rebase). `master` tip moves; nothing deploys
   (`autoDeploy=no` both services — re-verify at merge time as in 9B-5B preflight).
4. Optional staging deploy of the merge SHA (manual) + smoke: create app project via
   API, run one mock-executor job end-to-end (still mock by default env).
5. Rollback if needed: revert merge commit; migration downgrade `o1b2c3d4e5f6` only if
   the schema must go too (not expected to be needed — additive).

## 8. Remaining BLOCKED/UNKNOWN (unchanged by this review)

| Item | Class |
|---|---|
| E1 live Sandbox verification (payment method) | BLOCKED — owner action (§9C-2A) |
| E2 live provider probe (owner-run) | BLOCKED — owner action |
| Neon backup metadata | UNKNOWN — gates migration-bearing prod deploys only |
| Running-job cancellation (executor terminate wiring) | PARTIAL — queued-only shipped; design documented |
| Object storage + preview hosting | PARTIAL — contracts only |
| Branch protection (plan limit) | PARTIAL — procedural only |

**GO/NO-GO: GO** — push the branch and open the PR. The merge itself needs the
standard PR gate (green CI), and enabling sandbox execution remains a separate,
later authorization. No push/PR was made in this review pass.
