# ASSET — Phase 9C-5A: GitHub Actions Builder Executor

**Date:** 2026-12-20 · **Branch:** `feature/phase-9c3-real-builder` (extends `10400ec`;
local only — **not pushed, not deployed, no workflow ever dispatched**)
**Inputs:** 9C-3 implementation, 9C-3A review, 9C-4 zero-cost strategy, 9C-2A measurements.

## Outcome

`GitHubActionsExecutor` is implemented behind the existing `BuildExecutor` protocol
and **disabled by default** (double gate: `STUDIO_BUILDER_EXECUTOR=github-actions`
*and* `STUDIO_BUILDER_GITHUB_ENABLED=true`, plus token/public-URL presence checks —
any missing piece fails closed as `builder_unavailable`). Mock remains the default
executor; SandboxExecutor remains available but disabled. No real workflow was
dispatched in this phase (no PAT exists yet — creating one is the owner's 9C-5B action).

**Security verdict (the brief's gating question):** the architecture *can* execute
untrusted generated code without exposing GitHub tokens/secrets — **provided** the
bundle-download model below is used instead of checkout-based flows. The initially
considered checkout pattern was rejected because `actions/checkout` persists
credentials in the workspace by default, where build-time code could read them.
The implemented design eliminates that class entirely (§2).

---

## 1. Implementation

| Piece | Detail |
|---|---|
| `app/services/builder/github_executor.py` | `GitHubActionsExecutor(BaseExecutor)`: registers a job-scoped source bundle, dispatches `builder-build.yml` via REST (`POST …/dispatches`, inputs `job_id`+`bundle_url`), polls runs (matched by run-name `builder-{job_id}`), downloads `build-output` artifact, validates it, maps `result.json` to `BuildOutcome`. Timeout → cancels the run. Completed runs are untracked so `terminate()` never cancels finished work (defect found in review, fixed + tested). |
| Bundle delivery | `GET /api/v1/studio/builder/bundles/{job_id}?t=<hmac>&exp=<epoch>` — HMAC over `job_id\|exp` with the app secret, 15-min TTL, job-bound; wrong/expired → **404** (no existence leak). Bundles held in an in-process registry (single-process monolith assumption, same as job threads today). |
| `.github/workflows/builder-build.yml` | `workflow_dispatch` only; **`permissions: {}`**; **no checkout step**; no `secrets.*` referenced anywhere; bundle streamed from the signed URL and unpacked to `$RUNNER_TEMP/app`; iptables phases (below); result artifact (`result.json` + `dist/`) with 1-day retention. |
| `executor.py` factory | `github-actions` kind gated on `studio_builder_github_enabled`; sandbox gate unchanged |
| `service.py` | **Writable-surface enforcement** (new): agent/stub may only change `src/**`, `public/**`, `index.html`, `package.json` — toolchain files (`vite.config.ts`, tsconfigs, lockfile, `.github/`) are read-only server-side, closing the config-smuggling hole for *all* executors |
| `router/studio.py` | Bundle download endpoint (above) |
| `config.py` | `studio_builder_github_enabled/repo/workflow/public_base_url`, `github_builder_token` (env-only, never printed) |

## 2. Security analysis (threat-by-threat)

| Threat | Mitigation (implemented) | Residual |
|---|---|---|
| Token theft by generated code | Runner never receives the PAT (dispatch is API→GitHub server-to-server); workflow env contains only the signed bundle URL for one job (≤15 min, HMAC-bound, single job). No repo secrets are referenced by the workflow (`permissions: {}` + zero `secrets.` usages — asserted by test) | Bundle URL itself: anyone holding it within 15 min can fetch that one job's sources (not credentials, not other jobs). Accepted, documented |
| Checkout credential persistence | **No checkout step at all** — download-bundle model instead | None in this class |
| Metadata/internal endpoints | iptables OUTPUT: install phase = loopback + established + DNS + registry IPs only, then DROP; build/smoke = loopback + established + DROP. `169.254.169.254` unreachable in both phases. Trap always flushes rules | Runner agent's own established connection survives by conntrack — intended |
| Build-time code execution smuggling | Agent cannot write `vite.config.ts`/tsconfigs/lockfile/workflow files (server-side writable surface, tested); install uses `--ignore-scripts`; deps allowlisted at service layer (9C-1) | `npm install` (not `ci`) used because the template ships no lockfile yet — resolution happens in-runner; lockfile pinning is a 9C-5B follow-up |
| Artifact tampering / bombs | Server-side validation before storage: ≤25MB, ≤500 entries, no absolute/`..` paths, requires `result.json` + `dist/index.html`; artifact bytes are stored, never extracted by the API | Zip bombs within caps bounded by size limits |
| Cross-user access | Bundles/artifacts keyed by job UUID; endpoint requires per-job HMAC; surrounding job/project ownership checks unchanged | Registry is in-process only (monolith assumption, documented) |
| Cost runaway | No payment method on the account ⇒ GitHub hard-stops at the $12 included pool (9C-4 verified); executor additionally fails closed without token/config; workflow `timeout-minutes: 10` caps every run | Pool is shared with CI — dispatch budget cap is 9C-5B work, noted below |

**Fail-closed summary:** missing token, missing public base URL, disabled gate,
unknown executor kind, dispatch errors, poll timeouts, and malformed artifacts all
produce `builder_unavailable`/`build_failed` — never a silent fallback to local
execution (there is none).

## 3. Tests (all deterministic; zero network, zero provisioning)

New `tests/test_studio_builder_github.py` (12 tests) + existing suites:
- Lifecycle: dispatch→poll→artifact success (asserts dispatch inputs, no token in
  bundle URL/logs, smoke checks propagated, no cancel after completion)
- Build-failure result mapping; timeout → run cancelled; missing token → zero HTTP calls
- Disabled gate; artifact validation (traversal entry, missing dist rejected)
- Bundle token round-trip/expiry/wrong-job; endpoint 404s for bad/expired tokens, 200 for valid
- **Workflow posture asserted from source:** `permissions: {}`, no checkout, no
  `secrets.`, no credential persistence, `--ignore-scripts`, iptables present,
  retention-days 1, bundle URL never echoed
- Writable-surface: agent writing `vite.config.ts` → `invalid_files`, no version
- Service integration: GitHub executor (fake transport) persists version + stored artifact
- **Regression:** full Studio/agent subset **169 collected, exit 0**; ruff clean on new files

## 4. Cost verification

$0 spent in this phase (no dispatch ever fired — executor is config-gated and no PAT
exists yet). Steady-state projection (from 9C-4): each build ~1–3 runner-minutes
against the $12/mo included pool shared with CI; without a payment method the pool
exhausts to a hard stop, never a bill.

## 5. Limitations & next steps (9C-5B, separately authorized)

1. **Owner creates the fine-grained PAT** (repo-scoped: Actions write + contents read),
   sets `GITHUB_BUILDER_TOKEN`, `STUDIO_BUILDER_GITHUB_ENABLED=true`,
   `STUDIO_BUILDER_PUBLIC_BASE_URL`, `STUDIO_BUILDER_EXECUTOR=github-actions` on
   **staging only**, redeploys staging, and runs one live build end-to-end
   (the first real dispatch; expected cost: free-pool minutes only).
2. Generate+commit a real template `package-lock.json` so the workflow can use
   `npm ci` (today: `npm install --ignore-scripts` with resolved versions recorded).
3. Daily dispatch budget cap + pool-usage logging (protects shared CI minutes).
4. Running-job cancellation via GitHub cancel API behind the existing cancel endpoint.
5. Merge `builder-build.yml` to `master` **before** any dispatch (workflows only run
   from the default branch) — sequenced by the 9C-5B PR, not by this branch alone.

**Evidence:** branch-local commits on `feature/phase-9c3-real-builder` (unpushed);
test runs quoted in §3; workflow reviewed line-by-line against §2; no workflow was
dispatched, no sandbox provisioned, no secret read or printed.
Stopped after implementation and verification — **MockExecutor remains the default**
everywhere, and no real execution is claimed.
