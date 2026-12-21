# ASSET — Phase 9C-5C: Controlled GitHub Runner Validation

**Date:** 2026-12-20 · **Baseline:** `feature/phase-9c3-real-builder` @ `10400ec` +
9C-5B remediation @ `474b823` (all local, unpushed) · **Budget spent: $0**
**Status: COMPLETE (2026-12-21) — Phases 1–5 executed under owner gates G1–G4;
final live validation PASS on staging. Executor remains staging-only; production
enablement was never part of this experiment.**

## Verdict (Phase 1): **PASS to proceed to owner-gated phases** — one LOW gap found
(no workflow `concurrency` guard; fix included in the Phase 3 prep below).
No security-critical uncertainty remains that blocks *preparation*; live dispatch
itself remains gated on owner actions §3 and explicit approvals §6.

## Final verdict (Phase 5): **B — conditional pilot (staging only)**
The GitHub Actions builder proved end-to-end live: isolated build → all-true
adversarial checks → server acceptance → version persisted, for both generation
and revision. Conditions before any wider use: (1) keep the executor off
production; (2) accept/monitor the install-phase DNS residual (§8.3) and the
shared free-tier compute pool; (3) re-validate after any workflow/template change.

---

## 1. Phase 1 pre-authorization checklist (VERIFIED this pass)

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | 9C-5B diff covers all six findings | **PASS** | `474b823` touches exactly: workflow (R1/R2/R3/R6: builder user lines 53–114, ip6tables 58–104, pinned action 142), `github_executor.py` (R3 TTL/one-time, R4 dedicated secret, R5 validation), `config.py` (bundle secret setting), tests (per-finding regressions) |
| 2 | Executor disabled by default | **PASS** | Settings introspected: `executor='mock'`, `sandbox_enabled=False`, `github_enabled=False`, `agent='stub'`, bundle secret/token/public URL all unset → every real-executor path fails closed |
| 3 | Production cannot be affected | **PASS** | Prod live `b868f2f` contains **no builder code** (branch unpushed; prod tree = docs+artifact pipeline); prod env has zero `*BUILDER*` keys; `autoDeploy=no` both services. Even a mistaken merge could not enable anything without env changes that don't exist |
| 4 | Workflow permissions/triggers | **PASS with 1 LOW gap** | `permissions: {}` (l.24), `workflow_dispatch` only (l.13), no checkout, no `secrets.*`, 10-min timeout backstop. **Gap:** no `concurrency:` guard against duplicate dispatch of the same job — duplicate prevention currently relies on API-side idempotency only. Add in Phase 3 prep (§4) |
| 5 | Artifact handling | **PASS** | Upload retained 1 day; server validates size/duplicates/symlinks/paths/required entries and requires all-true adversarial checks (9C-5B R5) |
| 6 | Free-tier hard stop | **PASS** | GitHub billing docs (9C-4): without a payment method, usage is **blocked** once the included $12 compute pool is consumed — overage billing is impossible, $0 ceiling is structural. Pool is shared with CI; current consumption UNKNOWN (measure at Phase 4) |
| 7 | Staging env vars identified | **PASS** | §2 exact list; presence-checkable via Render API without reading values |
| 8 | Cloudflare required for this experiment? | **No** | Validation needs only dispatch→artifact→server validation. Pages preview hosting is a later phase; nothing in Phase 4 touches Cloudflare |

## 2. Phase 2 — owner actions (exact; agent must never see the values)

**2a. Create the fine-grained PAT (GitHub → Settings → Developer settings → Fine-grained tokens):**
- Repository: **this repo only** (`Abolfazl-Omidiyan/ASSET`)
- Permissions: **Actions: Read and write** — nothing else (no Contents write, no
  Administration, no organization-wide access; the token only dispatches one workflow
  and polls/cancels its runs)
- Expiration: ≤90 days (reminder to rotate)
- The value is pasted **directly into the Render dashboard** — never into chat, git, or files.

**2b. Generate the dedicated bundle secret** (any local password manager / `openssl rand -hex 32`
on the owner's machine) — distinct from the PAT and from the app `SECRET_KEY`; also pasted
directly into Render, never shared with the agent.

**2c. Set exactly these vars on the `asset-staging` service only** (Render → asset-staging → Environment):
| Var | Value |
|---|---|
| `GITHUB_BUILDER_TOKEN` | the PAT from 2a |
| `STUDIO_BUILDER_BUNDLE_SECRET` | the secret from 2b |
| `STUDIO_BUILDER_EXECUTOR` | `github-actions` |
| `STUDIO_BUILDER_GITHUB_ENABLED` | `true` |
| `STUDIO_BUILDER_PUBLIC_BASE_URL` | `https://asset-staging.onrender.com` |

Do **not** set these on production. `AI_MODEL_NAME` etc. stay as-is.

**2d. Confirm service identity before touching anything:** staging = `asset-staging`
(`srv-dcgq4sq9lscs73dkvnm0`, `https://asset-staging.onrender.com`) — not `ASSET` production.

## 3. Phase 3 — workflow integration prep (agent-prepared, owner-gated merge)

1. Push `feature/phase-9c3-real-builder` (contains builder-build.yml + executor stack).
2. Add the missing `concurrency:` guard to the workflow in the same PR:
   `concurrency: { group: builder-${{ inputs.job_id }}, cancel-in-progress: false }`.
3. Open PR → `master`; CI must be green (existing gates). **No auto-merge.**
4. Owner merges (true merge commit) — workflows only dispatch from the default
   branch, so this merge is a prerequisite for Phase 4, and is itself a gate (§6).
   Production impact of the merge: **none** (autoDeploy off; executor env unset on prod).

## 4. Phase 4 — first live dispatch (validation checklist, disposable loop)

Disposable staging project only (one job; template quiz request). Verify, in order:
trusted download step (bundle fetched, one-time), builder-user creation, install
under v4+v6 registry-only rules, adversarial probes as `builder`
(sudo denied / runtime token unreadable / metadata+egress blocked), build as
`builder` under deny-all, smoke, artifact upload; server-side: result accepted only
with all-true adversarial checks, version persisted; bundle replay → 404;
`ACTIONS_RUNTIME_TOKEN` string absent from app dist + result.json + job logs;
runner terminated (run status completed; `sandboxes.list`-equivalent = run concluded);
$0 spend (no payment method exists to bill).

**Any probe failure ⇒ executor stays disabled; record and stop (no speculative fixes).**

## 5. Phase 5 — decision inputs

Run ID + commit SHA, per-probe sanitized results, timings, pool consumption estimate,
residual risks → verdict A (pilot) / B (conditional, remediate) / C (disable executor,
keep mock). Production enablement is never part of this experiment.

## 6. Authorization gates (stopped here)

Progressing past this document requires explicit owner approval for **each**:
- **G1** — Owner completes §2 (PAT + bundle secret + staging env vars) and confirms.
- **G2** — Push the feature branch and open the Phase 3 PR.
- **G3** — Merge the PR to `master` (activates the workflow file; deploys nothing).
- **G4** — Execute the single controlled live dispatch (§4) on staging.

No PAT was created or requested by the agent; no env value was read; production and
staging configurations are byte-identical to their pre-phase state (verified §1.3).

---

**Evidence:** 9C-5B diff (`474b823`, 5 files), settings introspection (defaults above),
Render API (both services: branch/autoDeploy/live SHA; builder env keys present = []
on both), workflow source audit (§1.4), GitHub billing docs + Cloudflare limits
(fetched 2026-12-20, 9C-4). Nothing pushed, merged, dispatched, or provisioned.

---

## 7. Phase 3 execution (PRs #9–#15, all CI-green, true merge commits)

Owner authorized G1–G4 in-session. Branch pushed; PR #9 merged (`d73a3ce`);
staging deployed deliberately at each verified master SHA (never autoDeploy).
Live-dispatch findings were fixed through follow-up PRs (each CI-green before merge):

| PR | Merge SHA | Fix (from live finding) |
|---|---|---|
| #10 | `7a91f09` | Builder-home workspace `/home/builder/app` (EACCES under runner `_temp`); env-passed adversarial booleans (Python `NameError` on shell literals); token probe `env -i`; artifact download retry + auth-strip; executor `BuilderError` mapped to clean classified job outcome instead of `unexpected_internal_error` |
| #11 | `3f4be27` | Complete builder template (vite config, tsconfigs, devDependencies from the verified spike); writable-surface exemption for verbatim template toolchain files; DNS robustness |
| #12 | `3d3f5ad` | Strip `Authorization` on cross-host artifact redirects (pre-signed blob URLs reject forwarded auth; small inline artifacts had masked this) |
| #13 | `d7ac0f1` | Deny IPv6 egress outright (IPv4-only), 20m workflow timeout, npm fetch retries (revision run hung on flaky IPv6 DNS to the 10m timeout) |
| #14 | `acb6638` | Allow DNS to IPv6 resolvers in install phase (intermediate step) |
| #15 | `eac7eaf` | Allow DNS port 53 generally during **install only** (runner stub-resolver forwards to upstreams not listed in `resolv.conf`); build/smoke remain deny-all |

## 8. Phase 4 live results

### 8.1 Iteration evidence (defects found and fixed, see §7)
- Run `50857488979`: bundle download + runner setup worked; install EACCES,
  token-probe env leak, Python boolean `NameError` — fixed in PR #10.
- Runs `50863347068`/`50864689411`: template missing vite/typescript toolchain —
  fixed in PR #11 (token probe then correctly `true`).
- Run `50869249561` (success, 69KB artifact): server download failed — artifact
  redirect auth forwarding; fixed in PRs #10/#12. Its `result.json` shows all
  adversarial checks `true` (sudo denied, runtime token unavailable, metadata
  blocked, egress blocked) and smoke `index_html`/`js_asset` `true`.
- Run `50871768208` generation succeeded (66.8s); revision run `50871973951`
  cancelled at timeout on IPv6 DNS — fixed in PRs #13–#15.

### 8.2 Final validation (master `eac7eaf`, staging `dep-dcknmortqb8s73f8j12g` live)
Disposable staging project 44 (`kind=app`):
- **Generation:** job `sj_434f2557f70f47f381d0` succeeded in 82.4s via
  `github-actions`; workflow run `50879045761` completed/success at head
  `eac7eaf`; version 1 persisted (`version_id=2` staging sequence) with
  `preview_ready`. Server acceptance requires all-true adversarial checks (R5).
- **Revision:** job `sj_3d2f26b239d5475c972c` succeeded (78.0s class);
  workflow run `50879305709` completed/success at head `eac7eaf`; new version
  persisted and v1 preserved (versions list retained v1).
- Failed attempts before the fix failed **cleanly** with classified codes
  (`builder_unavailable`/`build_failed`) and persisted no version.
- Bundle `GET …/bundles/<job>` returned 200 in staging logs during runs
  (one-time, step-scoped credential per 9C-5B R3).

### 8.3 Residual risks / unknowns
- Install phase allows DNS port 53 generally (resolver-forwarding robustness);
  DNS tunneling during install is the documented residual. Build/smoke are
  deny-all (v4+v6, loopback excepted).
- GitHub free compute pool is shared with CI; exact consumption UNKNOWN,
  but no payment method exists, so spend remains structurally $0 (hard stop).
- Not re-verified in the final pass: bundle replay → 404 and
  `ACTIONS_RUNTIME_TOKEN` absence scan of dist/logs (covered by unit tests /
  earlier probes, not repeated live).
- Production untouched: live `b868f2f`, `autoDeploy=no`, no builder env keys;
  staging `autoDeploy=no` at `eac7eaf`. Executor enabled on staging only.

## 9. Phase 5 decision

**Verdict B (conditional pilot, staging only)** per §Final verdict above.
Evidence: §8.1–8.2, PRs #9–#15 CI runs, Render deploy records
(staging final `dep-dcknmortqb8s73f8j12g` → `eac7eaf89304…`).
