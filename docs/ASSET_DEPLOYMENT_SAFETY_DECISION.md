# ASSET — M0.1 Deployment Safety Decision

**Date:** 2026-12-19 · **Author:** Principal DevOps Engineer (M0.1)
**Scope:** Read-only assessment and this document. No pushes, merges, Render setting
changes, deployments, migrations or code changes were made. Render environment variable
values were never read. Evidence: local Git (`git verify` commands cited), GitHub API
(workflow runs, job logs), Render API (services, deploys) — all read-only, 2026-12-19.

**Classification:** VERIFIED · PARTIAL · UNKNOWN · REQUIRES ACTION.

---

## 1. Verified Git and deployment topology

### 1.1 Git state (VERIFIED)

| Ref | Points at | Contains |
|---|---|---|
| local `feature/ai-studio-projects-foundation` | `2e73095` | …→ `c88d180` → `93ca9bc` → `cd26eef` → `ce35f18` → `2e73095` |
| remote `feature/ai-studio-projects-foundation` | `524724f` | merge of `cb7d326` + `d215c84` (old `master`) |
| `master` (local = remote) | `5076fd8` | …→ `c88d180` → merge chain `ab941d6`/`0ebc7d0`/`5076fd8` |
| `docs/engineering-handover` | remote `ce35f18` | local is **1 ahead** (`2e73095`, unpushed — Milestone M0 forbade push) |
| Working tree | clean except nothing | `git status` clean after the docs commit |

Merge-base of `feature…` and `master` is `c88d180`. The only content commits `master` lacks
are the four on the local feature branch (`93ca9bc` 9A doc, `cd26eef` 9B UI, `ce35f18`,
`2e73095` handover docs). The three commits `master` has that the feature branch lacks
(`ab941d6`, `0ebc7d0`, `5076fd8`) are empty merge commits — no content divergence exists.

### 1.2 Render topology (VERIFIED via Render API)

| Service | Branch | autoDeploy | Plan | Live deploy | Live commit |
|---|---|---|---|---|---|
| `ASSET` (production, `assetaihub.ir`) | `feature/ai-studio-projects-foundation` | **yes** | free | `dep-dcj1cg3l550s73bcpoo0` (2026-12-19 05:31Z) | `524724f` |
| `asset-staging` | `master` | **no** (manual/API) | free | `dep-dcja1dmq1p3s73fohmt0` (2026-12-19 15:21Z) | `5076fd8` |
| `asset-staging-db` | — | — | free Postgres 16, **expires 2027-01-14** | — | — |

No third service exists in the workspace. No disks, object storage, Redis or workers.

### 1.3 CI gates (VERIFIED via GitHub API)

- `ci.yml` triggers on push to `main`/`master` and on **pull_request (any base)**. Pushes to
  the feature branch do **not** run CI.
- Latest runs: `master` green at `ab941d6`, `0ebc7d0`, `5076fd8`; **failure** on the PR run
  of `524724f` (API job: `test_revision_creates_new_version_and_preserves_old`, run
  50447561242, job 155658124557).
- Branch protection is unavailable (private repo, free plan) — VERIFIED by API response.

### 1.4 How a push/merge/manual deploy affects each environment (VERIFIED)

| Action | Effect |
|---|---|
| `git push github feature/ai-studio-projects-foundation` | **Production deploys immediately** (autoDeploy=yes), no CI, including a boot-time `alembic upgrade head` against the production DB |
| Merge feature→`master` and push | CI runs on push; **staging does NOT deploy** (autoDeploy=no) — a manual/API deploy is a separate, deliberate step |
| Manual deploy via Render API on either service | Deploys that service's tracked branch HEAD regardless of CI |
| PR from any branch | Runs CI without deploying anything — the only current CI path for feature work |

---

## 2. Commit ancestry and revision-fix status

| Commit | Content (verified via `git show --stat`) | In staging `5076fd8` | In production `524724f` |
|---|---|---|---|
| `524724f` | Merge `cb7d326` into old master; **no own content** | no | **live** |
| `cb7d326` | P0 fix: revision `RequirementState` persistence + game-type heuristic (3 files, +53/−24) | yes | **yes** |
| `437b26a` | Typed failure classification, **revision crash fix**, false-success guards (+660 incl. 421-line test file) | **yes** | **no** |
| `17685fe`, `c88d180` | Verification-issue logging; actionable V2 validation errors | **yes** | **no** |
| `93ca9bc`, `cd26eef` | Phase 9A doc; Phase 9B UI (docs/UI only, no API change) | no | no |
| `5076fd8` | Empty staging-acceptance merge (no content beyond `c88d180`) | **live** | no |
| `ce35f18`, `2e73095` | Handover documents (this branch `docs/engineering-handover`) | no | no |

**Revision/version-history fix status (VERIFIED):** the defect — a revision emits
`['status','status','error','done']` with no `version` event, so conversational revisions
never create history — is **present in production** (CI log at `524724f`) and **fixed on
staging** by `437b26a` (+ `cb7d326`, already in both). Staging's CI run is green and the
failing test passes there.

**Corrections to the Milestone 0 report (VERIFIED):** §11.2/§13.A said production contains
"no" Phase 8H fixes. Precisely: production has `cb7d326` but lacks `437b26a`, `17685fe`,
`c88d180`. The production failure is exactly the gap those three commits close.

---

## 3. Deployment risks

| # | Risk | Class | Evidence |
|---|---|---|---|
| R1 | Any push to the feature branch deploys to production with no CI gate and runs a boot-time migration on the production DB | REQUIRES ACTION | §1.4 |
| R2 | Production runs a commit that fails its own CI (revision-version defect live for users) | REQUIRES ACTION | §2, run 50447561242 |
| R3 | No branch protection exists (plan limitation); nothing enforces a review gate on `master` or the production branch | PARTIAL (mitigatable only by Render settings + discipline) | §1.3 |
| R4 | Staging DB expires 2027-01-14; losing it loses the acceptance environment, not production data | REQUIRES ACTION (deadline) | §1.2 |
| R5 | CI cannot gate the feature branch on push; only PRs gate it | VERIFIED | §1.3 |
| R6 | The four unpushed local commits (9A doc, 9B UI, two docs) exist only on this machine | REQUIRES ACTION (backup) | §1.1 |
| R7 | "Tests pass ⇒ safe to integrate" is not assumed here: the 9B UI commit has never run CI at all, and `cb7d326` passed tests while production still failed — the failing test targets behavior fixed by a *different, later* commit | VERIFIED | §2, §1.3 |
| R8 | Production DB (external/Neon) metadata and backup posture unverifiable with current access; migrations are forward-only, so a bad deploy cannot be rolled back at the schema level | UNKNOWN | Milestone 0 §19.5 |

---

## 4. Candidate deployment strategies

### Strategy A — "Trunk-gated": production tracks `master`, autoDeploy off (RECOMMENDED)

- Production `ASSET` → branch `master`, `autoDeploy=no`; deploys are explicit (dashboard/API)
  and only after a green CI run on `master`.
- Staging `asset-staging` stays on `master`; optionally enable autoDeploy there so staging
  always equals the latest green `master`.
- All work happens on feature branches merged to `master` **via PR** (PRs run CI today);
  `docs/engineering-handover` folds in the same way.
- The feature/`ai-studio-projects-foundation` branch is retired after its content merges.

### Strategy B — "Feature-branch staging": production keeps the feature branch, autoDeploy off

- Production stays on `feature/…` but with `autoDeploy=no`; promotion is a manual deploy of
  a CI-gated commit (PRs from the feature branch to itself/a docs base trigger CI).
- No branch reconciliation needed; environments keep diverging; two branches must be kept
  in sync manually forever.

### Strategy C — "Environment branches" (NOT RECOMMENDED)

- Long-lived `production` branch + `master`; merge master→production to release.
- Adds a third integration surface with the same manual-sync problem that created R1/R2.

---

## 5. Recommendation

**Strategy A.** Rationale:

1. It makes the dangerous action impossible rather than discouraged: pushing feature work
   can never touch production, because production no longer tracks a feature branch.
2. It matches the discipline the project already documents (`docs/DEPLOY_RENDER.md`
   staging-first promotion) — production currently *violates* its own runbook.
3. Single trunk (`master`) ends the divergence class of problems (R1/R3) with zero new
   infrastructure; PRs already run CI, so the gate exists today.
4. Strategy B keeps two environments permanently divergent and relies on humans remembering
   not to push; that is the exact failure mode already realized in production.

Trade-off: promotion becomes a deliberate manual deploy (one API call/dashboard click) —
acceptable at this scale, and it is what the runbook already prescribes.

---

## 6. Prerequisites and rollback

### Prerequisites to execute Strategy A (each REQUIRES ACTION, none performed here)

1. Render API/dashboard: set service `ASSET` (`srv-dbag948m7kps738o7vfg`) branch to `master`
   and `autoDeploy=no`. One `PATCH /v1/services/srv-…` call. Do this **before** any branch
   push.
2. Reconcile branches: PR the local feature branch (4 commits) into `master`; CI runs on the
   PR; merge only on green.
3. After merge, run a manual staging deploy, verify, then a manual production deploy of the
   same `master` commit — bringing `437b26a`/`17685fe`/`c88d180` and the 9B UI to production
   deliberately.
4. Optionally enable staging autoDeploy (deploys latest green `master` automatically).
5. Decide staging-DB fate before 2027-01-14 (upgrade plan or rebuild runbook).
6. Rotate the GitHub/Render tokens shared in chat.
7. Unresolved before any production deploy touching schema: confirm Neon backup availability
   (UNKNOWN, R8) and rehearse `alembic downgrade` (runbook exists; rehearsal not evidenced).

### Rollback considerations

- Code rollback: Render "redeploy previous commit" via API (`POST /v1/services/{id}/deploys`
  with the prior commit) — works because images are immutable; verify by deploy id.
- **Schema rollback is the hard limit**: migrations are forward-only in practice;
  `alembic downgrade` is untested against Neon. Therefore: no production deploy of a
  migration-bearing commit until (a) backup is confirmed and (b) the downgrade or
  restore path is rehearsed on staging. The current unpushed commits (docs/UI only) carry
  **no migrations**, so Strategy A execution itself is schema-safe.
- Data: staging and production DBs are separate; no staging action can corrupt production.

---

## 7. GO / NO-GO for Phase 9B-0

**GO — conditional.**

Phase 9B-0 is a read-only assessment and does not depend on the deployment repair; it can
start immediately. The GO carries two conditions:

1. **Condition 1 (blocking for 9B *implementation*, not for 9B-0):** execute Strategy A
   (§6.1) before any builder code, branch or migration exists — the builder must be born
   into a topology where pushes cannot reach production.
2. **Condition 2:** the staging-database expiry decision is made before the first
   staging deploy of builder work (hard deadline 2027-01-14).

**NO-GO** remains in force for: pushing the feature branch (deploys production), any Render
setting change, and any migration-bearing deploy — until Conditions 1–2 and the backup
verification are complete.

---

## 8. Evidence index

- Git: `git merge-base`, `git merge-base --is-ancestor`, `git log --format='%P'`,
  `git show --stat` for every commit in §2 (commands run 2026-12-19, outputs quoted above).
- GitHub API: `actions/runs`, `actions/runs/50447561242/jobs`, `actions/jobs/155658124557/logs`
  (failure: `test_revision_creates_new_version_and_preserves_old`, `1 failed, 508 passed`),
  `pulls?state=open` (0), `branches/master/protection` (unavailable on plan).
- Render API: `/v1/services` (2 services), `/v1/services/{id}/deploys` (live commits),
  `/v1/services/{id}/custom-domains`, `/v1/postgres` (`expiresAt` 2027-01-14), `/v1/owners`,
  `/v1/projects`. No writes; no environment-variable reads.
