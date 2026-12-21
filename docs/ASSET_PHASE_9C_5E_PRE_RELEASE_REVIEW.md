# ASSET — Phase 9C-5E Phase 1: Pre-Release Review (Install-Policy Release)

**Date:** 2026-12-21 · **Baseline reviewed:** `fbfef9c` (9C-5D) on
`feature/phase-9c3-real-builder`, diff vs `6e21b94` (9C-5C) · **Budget: $0**
**Status: PHASE 1 COMPLETE — STOPPED for owner authorization before any push.**
Production `b868f2f` untouched; staging `eac7eaf` (read-only verified, §7).

## Verdict: **PASS to Phase 2 (push + PR), with one audit-driven tightening applied**

No blocking findings. One LOW finding from this audit (lockfile
`hasInstallScript` / integrity-format enforcement) was fixed locally in the
same commit as this doc and re-tested (§3.4, §6). Nothing has been pushed,
merged, deployed, or dispatched.

---

## 1. Diff under review (since `6e21b94`)

7 files, +1827/−29 in `fbfef9c` (this phase adds the §3.4 tightening + this doc):

| File | Change |
|---|---|
| `.github/workflows/builder-build.yml` | `npm install` → `npm ci --ignore-scripts`; DNS-containment comment |
| `apps/api/app/services/builder/service.py` | `TEMPLATE_DEV_DEPENDENCIES`; `_load_template_lockfile`; `ensure_template_lockfile`; `validate_dependency_policy`; enforced in `execute_app_job` |
| `apps/api/app/services/builder/template_package_lock.json` (new) | Pinned lockfile (1348 lines) |
| `apps/api/app/services/builder/github_executor.py` | Policy choke point in `create_workspace` (+ one ruff `noqa` cleanup) |
| `apps/api/app/services/builder/agent.py` | Policy (non-mock) in `_run_build_tool` before dispatch |
| `apps/api/tests/test_studio_builder_github.py` | 6 policy tests + choke-point test; posture requires `npm ci` |
| `docs/ASSET_PHASE_9C_5D_INSTALL_EGRESS_HARDENING.md` | 9C-5D deliverable |

Out of scope of the diff (unchanged, previously merged/verified): executor
protocol, bundle signing, artifact validation, job service, schema/migrations
(none), `apps/web`, production code paths. Note: the worktree's local `master`
ref is stale (pre-dates merged PRs #9–#15); authoritative master is `eac7eaf`
per Render/GitHub records from 9C-5C. A Phase-2 PR should therefore show only
the 9C-5D+9C-5E delta — to be confirmed at PR open, before any merge decision.

## 2. Entry-point verification (item 3–4)

Exhaustive search of `apps/api/app` for executor execution sites. There are
exactly **two** `executor.execute(...)` call sites, and both are policy-gated:

| Path | Validation | Evidence |
|---|---|---|
| Studio service — `studio_job_service.py:630` → `execute_app_job` (`service.py:357`) | `validate_dependency_policy` at `service.py:415-416`, **before** `get_executor()` (425) and before any final-build reuse (hash-matched reuse happens after validation) | Code order + `test_service_maps_executor_builder_error_to_clean_outcome` |
| Agent tool — `agent.py:192` `executor.execute` in `_run_build_tool` | For non-mock executors: `ensure_template_lockfile` + policy at `agent.py:186-187`, before `execute`; violations return a tool error to the loop (agent can repair) | Code + agent suites green |
| GitHub executor choke point — `github_executor.py:216` in `create_workspace` | Re-validates before `build_bundle_tar`/`register_bundle`; no bundle, no dispatch on failure | `test_github_executor_choke_point_rejects_before_dispatch` asserts **zero HTTP calls** |

Alternate-path analysis:
- **No other API/execution path exists.** `execute_app_job` is called only from
  `studio_job_service.py:630`; `BuilderAgent` is constructed only in
  `service.py:402`; recovery path (`_already_built`) only republishes a
  preview ref — no execution.
- **SandboxExecutor** (`BaseExecutor.execute`): reachable only via the two gated
  call sites above (agent gate: name `sandbox` ≠ `mock` ⇒ validated; service:
  always validated). Its `create_workspace` allocates a VM, but policy runs
  *before* `execute` on both paths, so rejected sets allocate nothing. It also
  remains double-gated off (`studio_builder_sandbox_enabled=False` default).
- **MockExecutor exemption (agent only):** mock never runs npm or network; it is
  the default and the test double. Service-level validation still applies to
  mock-driven jobs; the GitHub choke point covers the only networked executor.
  This is a deliberate, documented boundary — not a bypass to a real runner.
- **Direct executor calls** exist only in tests.

## 3. Lockfile audit (item 5) — independent script, `template_package_lock.json`

- lockfileVersion **3**, name `asset-app`, **73** package entries (72 non-root).
- Root dependencies ≡ template allowlist (8 names: react, react-dom, @types/node,
  @types/react, @types/react-dom, @vitejs/plugin-react, typescript, vite). ✔
- **Every** non-root `resolved` URL: scheme `https`, host `registry.npmjs.org`
  (72/72). No URL/git/file specs anywhere. ✔
- **Integrity:** 72/72 present and well-formed `sha512-…` (base64-decodes to
  64 bytes each). ✔ (npm ci additionally verifies hashes against fetched
  tarballs at install — a mismatch fails the install closed.)
- Install scripts: **one** entry carries `hasInstallScript` —
  `node_modules/fsevents` (optional macOS watcher dep; platform-skipped on the
  Linux runner, and `--ignore-scripts` suppresses it regardless). See §3.4.

### 3.4 Audit-driven tightening (applied this phase, local only)
The 9C-5D validator checked integrity *presence* only and said nothing about
`hasInstallScript`. Strengthened in `validate_dependency_policy`:
- integrity must match `^sha512-[A-Za-z0-9+/]+={0,2}$`;
- `hasInstallScript` is rejected for every entry **except** the single named
  `node_modules/fsevents` exception above.
Tests added for both (`bad_integrity_format`, `sneaky_install_script` mutations
in `test_dependency_policy_rejects_off_registry_or_unpinned_lockfile`).

## 4. package.json override resistance (item 6)

A generated/agent-written `package.json` cannot override the policy:
- Top-level keys ⊆ {name, private, type, dependencies, devDependencies, scripts}
  — `overrides`/`workspaces`/`resolutions` smuggling is rejected.
- `scripts` must be exactly `{"build": "tsc -b && vite build"}` — no
  preinstall/postinstall/prepare or build-script substitution.
- Dependency names ⊆ template allowlist; specs must match a registry-semver
  regex (URLs, `git+`, `file:`, `link:`, `npm:`, `latest`, `*` all rejected).
- Lockfile root deps must equal package.json deps; lockfile must be present
  (or injected only when package.json is *exactly* the template shape —
  `ensure_template_lockfile` cannot legitimize a deviating spec).
- `.npmrc`-style injection is impossible: file-extension allowlist in
  `validate_files` rejects extensionless/dotfile configs, writable-surface
  enforcement rejects non-template toolchain changes, and builder processes
  run with `env -i` (no inherited npm config).
- Tested: URL/git/file/link/npm/latest/`*` specs, non-allowlisted package,
  overrides key, script tampering — all rejected pre-dispatch (§6).

## 5. `npm ci --ignore-scripts` behavior (item 7)

- `npm ci` installs exactly the lockfile tree, deletes `node_modules` first,
  and **fails** if lockfile and package.json are out of sync (mirrored by the
  server-side root-match check).
- `--ignore-scripts` suppresses all lifecycle scripts (incl. the fsevents
  exception) — no dependency code executes during install; the only network
  actor is npm fetching the 72 pinned `registry.npmjs.org` tarballs and
  verifying their sha512 integrity.
- Locally executed end-to-end in 9C-5D (clean dir → `npm ci` → `npm run build`
  → dist). Workflow retains the same flags + retries/timeout as the live-proven
  install step; the only change is install→ci with a now-present lockfile.

## 6. Tests (item 9)

- Builder suites (`github`, `real`, `foundation`, `llm_json_retry`): **exit 0**,
  including the 9C-5D policy tests and this phase's two new mutations.
- **Full available backend suite** (`tests/`, run as builder suites + remainder):
  **exit 0** both parts.
- Ruff: clean (`app/services/builder`, github tests).
- Failed-validation⇒no-dispatch evidence: choke-point test (zero HTTP calls);
  service order (validate before `get_executor`); agent tool-error path.

## 7. Production/staging confirmation (item 10, read-only)

Render API (values never read or printed):
- **PROD** `srv-dbag948m7kps738o7vfg`: `autoDeploy=no`, live, SHA `b868f2fd04e2…` ✔
- **STAGING** `srv-dcgq4sq9lscs73dkvnm0`: `autoDeploy=no`, live, SHA `eac7eaf89304…` ✔
- Local settings introspection: executor default **`mock`**, sandbox disabled,
  github executor disabled, agent `stub` — production cannot be affected by
  this branch (no builder env is set there; staging builder env was owner-set
  in 9C-5C and is re-verified in Phase 3, not read here).

## 8. Residual risks carried into release (unchanged from 9C-5D)

DNS install-phase general-53 allowance remains (driverless post-policy);
shared-kernel runner residual; first live `npm ci` run still unproven (Phase 4
Test A is exactly that proof); adversarial live rejection unproven (Phase 4
Test B). None of these block push/PR; all block merge/deploy/dispatch without
their respective gates.

---

**STOP — authorization requested:** Phase 2 (push `feature/phase-9c3-real-builder`,
open PR vs master, run CI, report — no merge) requires explicit owner approval.
Nothing external has been changed in Phase 1.
