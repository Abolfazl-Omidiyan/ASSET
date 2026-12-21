# ASSET — Phase 9C-5E Phase 3: Staging Release Record

**Date:** 2026-12-21 · **Authorization:** owner-approved Phase 3 (merge +
staging-only deploy); Phase 4 live validation NOT yet authorized ·
**Budget spent: $0**

## Outcome

PR #16 merged to `master`; staging deployed at the merge commit and verified
live. Production untouched. No builder workflow dispatched.

## 1. Pre-merge re-check (all pass, re-verified immediately before merge)

- PR #16: `open`, `mergeable: true`, `mergeable_state: clean`
- Head: `feature/phase-9c3-real-builder` @ `e6825acc290655e04c21242536b412795194a659`
- Base: `master` @ `eac7eaf89304bde86f40ad4fe9070dc5dee436ed`
- CI run `50882882278` (pull_request, head `e6825ac`): **completed/success**
  (API + Web + Docker jobs)
- Reviews: none recorded (owner-merged; no branch-protection approval gate)
- **Files (exactly the 9 reviewed):** `.github/workflows/builder-build.yml`,
  `agent.py`, `github_executor.py`, `service.py`,
  `template_package_lock.json` (new), `test_studio_builder_github.py`,
  `docs/ASSET_PHASE_9C_5C_CONTROLLED_RUNNER_VALIDATION.md` (9C-5C results doc,
  part of the reviewed baseline), `docs/ASSET_PHASE_9C_5D_…md` (new),
  `docs/ASSET_PHASE_9C_5E_PRE_RELEASE_REVIEW.md` (new). Nothing else.

## 2. Merge

- Merge method: true merge commit via GitHub API (`merge_method: merge`)
- **Master merge commit: `7f36c786b487815c2b3eb50f5a3109b140d5d9c4`**
  (verified via `branches/master` immediately after merge)
- Post-merge master CI is GitHub's responsibility on push to master; the
  merged tree is identical to the CI-green head `e6825ac` plus the merge.

## 3. Staging deployment (only)

- Service: `asset-staging` (`srv-dcgq4sq9lscs73dkvnm0`), branch `master`,
  `autoDeploy=no` (confirmed before deploy, unchanged)
- **Deployment ID: `dep-dcko9ktbedkc73fu5uc0`**
- Trigger: manual `POST /deploys` (`clearCache=do_not_clear`)
- **Deployed commit: `7f36c786b487815c2b3eb50f5a3109b140d5d9c4`** — exact
  merge SHA ✔ (deploy record commit authoritatively `7f36c78…`)
- Progression: `build_in_progress → update_in_progress → live`

### Health checks
- Render deploy status: **live** at `7f36c78`.
- `GET https://asset-staging.onrender.com/` → 200 (web SPA).
- `GET /api/v1/studio/projects` → **401** (auth-gated API route responding
  through the web proxy — API process up and routing; not 404/502).
- `/health` on the web domain returns the SPA 404 shell (the JSON health
  routes are on the API app host, `main.py:110-135`); this is expected on
  this domain and is not treated as an API health failure given the 401 above
  plus Render `live` status.

## 4. Production isolation evidence

- **PROD** (`srv-dbag948m7kps738o7vfg`): `autoDeploy=no`, status `live`,
  SHA **`b868f2fd04e2…`** — byte-identical to the pre-phase baseline. No
  deploy, merge-to-prod-branch, or config call was made against production.

## 5. Executor configuration

- **Code defaults (verified by settings introspection on the reviewed tree):**
  `studio_builder_executor='mock'`, `studio_builder_sandbox_enabled=False`,
  `studio_builder_github_enabled=False`, agent `stub`. MockExecutor remains
  the default everywhere env does not override. ✔
- **Staging:** builder env was owner-set in 9C-5C (executor `github-actions`
  enabled for the conditional pilot) and **was not modified by this phase** —
  the only staging mutation was the deploy trigger above. Render's env-list
  endpoint returned HTTP 404 on this pass for both services, so env values
  were **not re-read** (no credential inspection attempted the values either);
  configuration continuity is evidenced by: (a) no env-write calls in this
  phase, (b) 9C-5C live `github-actions` runs at `eac7eaf` under that same
  configuration, (c) pilot restrictions from 9C-5D §6 remain in force
  (owner-operated staging accounts only; no access broadened).
- **Production:** no builder env set (per 9C-5B/5C verified state); prod
  contains no builder code at `b868f2f`.
- **No builder workflow dispatched in Phase 3:** latest `builder-build.yml`
  runs remain `50879045761` / `50879305709` (9C-5C, `eac7eaf`).

## 6. Spend

**$0.** No billing settings touched, no paid resources provisioned, no
payment method added. Merge + deploy + prior CI all within existing free
allowances.

---

**STOP — awaiting separate authorization for Phase 4** (two controlled live
jobs: benign `npm ci` build + adversarial dependency-policy rejection). This
doc is committed locally only (not pushed).
