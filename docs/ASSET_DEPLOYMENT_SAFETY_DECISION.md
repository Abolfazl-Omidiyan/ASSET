# ASSET — M0.1: Deployment Topology & Branch Safety

**Date:** 2026-12-20 (supersedes the 2026-12-19 version at commit `4a2c78f`;
that version remains in Git history. Three of its load-bearing facts have since
changed — Strategy A was executed, PR #6 was merged, staging moved — see §8.)
**Author:** Principal DevOps Engineer (M0.1 re-verification)
**Scope:** READ-ONLY assessment and this document. No push, merge, cherry-pick, rebase,
reset, branch switch for deployment, Render setting change, deploy, migration, database
change, or application-code change was made. No `.env` or credential/environment values
were read (GitHub/Render APIs used read-only; tokens held in-process, never printed).
`apps/web/AGENTS.md` verified unmodified. Working tree preserved (two pre-existing
untracked docs from Phase 9B-2/9B-3 remain untouched).
**Classification:** VERIFIED · PARTIAL · UNKNOWN · REQUIRES ACTION

---

## 1. Verified current Git topology (2026-12-20, live)

| Ref | SHA | Notes |
|---|---|---|
| local `feature/ai-studio-projects-foundation` (HEAD) | `fdf2106` | Working tree clean except two untracked docs (9B-2, 9B-3) |
| `github/integration/phase8h-9b` | `fdf2106` | Identical tip to local feature |
| `github/docs/engineering-handover` | `fdf2106` | Same tip again — all local work is remote-backed |
| `github/master` (= `github/HEAD`) | `da08fbe` | PR #6 merge commit (2026-12-20, Phase 9B-3) |
| local `master` | `5076fd8` | **Stale** — behind remote by 8 (the PR #6 merge + its 7 commits); harmless, nothing tracks local |
| `github/feature/ai-studio-projects-foundation` | `524724f` | Stale; **no Render service tracks this branch any more** |
| `github/release/phase-2b-rc1` | `efa1a7f` | Unrelated line; untouched |

Divergence, precisely: local feature is 7 ahead of `github/master` by commit count and
`github/master` is 3 "ahead" by the empty Phase 8H staging merges — but content-wise
there is **no divergence**: `da08fbe`'s tree equals `fdf2106`'s tree (verified Phase 9B-3),
and `5076fd8`'s tree equals merge-base `c88d180`'s tree. `merge-base(master, integration)`
= `fdf2106` itself after the merge; `merge-base(master, remote feature)` = `524724f`.

**No service is exposed to an accidental push today (VERIFIED, §3):** both Render services
track `master` with `autoDeploy=no`. The pre-9B-3 hazard — "push feature ⇒ production
deploys" — is closed.

## 2. Commit ancestry and the revision/version-history fix

Ancestry checked individually (`merge-base --is-ancestor`); subjects/parents from `git log`.

| Commit | Parents | Subject | In master | In remote feature | In integration |
|---|---|---|---|---|---|
| `524724f` | `cb7d326` + `d215c84` | Merge remote-tracking branch 'github/master' into feature… | ✓ | ✓ (tip) | ✓ |
| `cb7d326` | `d870106` | P0 production generation failure fix and regression | ✓ | ✓ | ✓ |
| `437b326`→`437b26a` | `524724f` | Typed failure classification, **revision crash fix**, false-success guards | ✓ | ✗ | ✓ |
| `17685fe` | `437b326`→`437b26a` | Verification-issue logging | ✓ | ✗ | ✓ |
| `c88d180` | `17685fe` | Actionable V2 validation errors + contract prompt | ✓ | ✗ | ✓ |
| `5076fd8` | `0ebc7d0` + `c88d180` | Empty staging-acceptance merge (tree == `c88d180`) | ✓ (tip parent chain) | ✗ | ✗ |
| `2e73095` | `ce35f18` | Docs: Milestone 0 baseline update | ✓ (via PR #6) | ✗ | ✓ |
| `fdf2106` | `216ccb3` | Docs: Phase 9B-1 readiness plan | ✓ (via PR #6) | ✗ | ✓ (tip) |
| `da08fbe` | `5076fd8` + `fdf2106` | Merge pull request #6 (Phase 9B-3) | ✓ (tip) | ✗ | ✗ |

**Revision/version-history fix status (VERIFIED):**
- The defect: conversational revisions never created versions (`['status','status','error','done']`, no `version` event) — CI-proven at `524724f` (M0 §13.A, run 50447561242).
- `cb7d326` (revision `RequirementState` persistence — part of the fix) **is in production's live commit** `524724f`.
- The completing fixes (`437b26a` revision-crash guard `NameError: result`, classification, false-success guards; `17685fe`; `c88d180`) are **in staging** (live `da08fbe` tree proven end-to-end in Phase 8H/9B-3, incl. restore-chain v3/v4) and **on `master`**, but **not in production's live commit** and **not on the remote feature branch**.
- Safest integration path already executed: PR #6 (integration → master, CI-gated, true merge). What remains is only the deliberate production promotion of `da08fbe`, currently **halted by owner decision** (Phase 9B-3 C5) because live generation is blocked by an external provider HTTP 400 — a provider-side condition identical for any deploy target, not a code or branch issue.

## 3. Verified deployment topology (Render API, read-only, 2026-12-20)

| Service | ID | Branch tracked | autoDeploy | Live deploy | Live commit |
|---|---|---|---|---|---|
| **ASSET** (production, `assetaihub.ir`) | `srv-dbag948m7kps738o7vfg` | **`master`** | **`no`** | `dep-dcj1cg3l550s73bcpoo0` | `524724f4329e` |
| **asset-staging** | `srv-dcgq4sq9lscs73dkvnm0` | **`master`** | **`no`** | `dep-dcjfjgc0916s73aku8gg` | `da08fbe0372d` |
| `asset-staging-db` | `dpg-dcgq2qom7kps739itk60` | — | — | free Postgres, **expires 2027-01-14T20:22:03Z** | — |

(Service plan tier was not re-evidenced in this pass's payloads — **PARTIAL**; M0 recorded free tier for both. No disks/object storage/workers exist per M0/9B-0; not re-inventoried here.)

**Exact effect of each action today (VERIFIED):**

| Action | Production effect | Staging effect |
|---|---|---|
| Push to `feature/ai-studio-projects-foundation` | **none** — no service tracks it, autoDeploy off everywhere | none |
| Push/merge to `master` | CI runs; **no deploy** (autoDeploy=no) | CI runs; **no deploy** |
| PR opened (any base) | CI runs only | CI runs only |
| Manual/API deploy on a service | Deploys that service's tracked branch HEAD (`master`) — deliberate, auditable | Same, per-service |

CI gates (`.github/workflows/ci.yml`, VERIFIED): push to `main`/`master` + pull requests.
Latest evidence: PR #6 run **50521065262** success (all jobs); master push run
**50542371410** on `da08fbe` success (all jobs). `Keep Render awake` cron runs are
flaky by nature (mixed success/failure at `da08fbe`) and are not merge gates.
Open PRs: **0** (PR #6 merged 2026-12-20). Branch protection: still unavailable on
this plan (**PARTIAL** — protection is procedural: nobody can auto-deploy, merges are PRs).

## 4. Production and staging deployment risks

| # | Risk | Class | Evidence / status |
|---|---|---|---|
| R1 | Push deploys production unattended | **VERIFIED RESOLVED** | Both services `master` + `autoDeploy=no` (§3). The mechanism that caused the current prod/staging split is dismantled. |
| R2 | Production runs `524724f`, whose CI API job failed; revision defect live for users | **VERIFIED OPEN** | Live deploy unchanged. Fix exists on master/staging; promotion halted at 9B-3 C5 pending provider recovery + owner GO. |
| R3 | No branch protection (plan limit) — a direct push to `master` is possible, though it would only run CI + sit undeployed until manual deploy | PARTIAL | Procedural control only; blast radius now limited to CI noise, not deployment. |
| R4 | `asset-staging-db` free Postgres **expires 2027-01-14** | REQUIRES ACTION (deadline) | Verified expiry timestamp. Decision (9B-1 §3: upgrade ~$7/mo recommended / rebuild / migrate) still open; needed before next staging acceptance cycle depends on it. |
| R5 | Production boot-time migrations have **no identity guard** (staging has `staging_guard.py`; prod runs `alembic upgrade head` against whatever `DATABASE_URL` holds) | VERIFIED OPEN (structural) | Nil risk for the pending `da08fbe` promotion (zero migrations in PR #6 diff — verified 9B-2 §4). Must be fixed before any migration-bearing production deploy. |
| R6 | Production database metadata/backup unverifiable (external DB; see §6) | UNKNOWN | Blocks migration-bearing deploys and any data-level rollback planning. |
| R7 | Live generation currently broken environment-wide by provider HTTP 400 | VERIFIED (external) | Phase 9B-3 C4: deterministic 2/2 fast-fail on staging with a backend tree identical to earlier same-day successes. Not a topology/code risk; tracked here because it gates the R2 promotion. |
| R8 | Local `master` ref stale (behind 8); remote feature branch stale | PARTIAL | Confusion risk only. Retire/align refs during hygiene (§7) so nobody acts on wrong pointers. |

## 5. Target deployment strategies

### Strategy A — Trunk-gated (RECOMMENDED; already implemented)
- Production and staging both track `master`; `autoDeploy=no` on both; all changes via PR
  (CI-gated); deploys are explicit manual/API actions of a verified SHA.
- **Rationale (reaffirmed with evidence):** the dangerous action is now structurally
  impossible — no push anywhere deploys anything (R1 closed, VERIFIED). Single trunk ends
  the divergence class that produced R2. Promotion cost is one deliberate deploy call,
  matching the project's own `docs/DEPLOY_RENDER.md` runbook. This strategy is no longer
  a proposal; it is the running topology, and Phase 9B-3 executed its first cycle
  (PR → CI → staging deploy) successfully.
- Trade-off accepted: manual promotion latency; no branch protection (plan) — procedural.

### Strategy B — Feature-branch tracking with autoDeploy off (not recommended)
- Keep production on `feature/ai-studio-projects-foundation`, autoDeploy off, manual promotes.
- Rejected: permanently divergent environments, manual sync forever, and it was the exact
  ambiguity that let production drift onto a CI-failing commit. No benefit over A now that
  A is already in place.

### Strategy C — Environment (long-lived) branches (not recommended)
- Separate `production` branch merged from `master` per release. Adds a third integration
  surface and the same manual-sync failure mode as B. Rejected.

## 6. Unresolved production-database (Neon) questions — UNKNOWN

Production DB is external PostgreSQL. Repo docs say only "Neon, Supabase or equivalent"
(`docs/DEPLOY_RENDER.md:10,52,143`) — vendor not even pinned down in-repo. No Neon access
was used or sought in this assessment; no connection strings or env values were read.
Owner must record (metadata only, no secrets):

1. Vendor + project/org identity and plan tier; storage/compute limits.
2. Backup/PITR availability, retention window, and last successful restore test.
3. Connection limits/pooling mode (relevant to boot-time migrations + job threads).
4. Whether an identity guard equivalent to `staging_guard.py` can/should be added for
   production before the next migration-bearing deploy (R5).
5. Confirm the `asset-staging-db` replacement decision before **2027-01-14** (R4).

Until 1–3 are answered: **no migration-bearing production deploy** (the pending
`da08fbe` promotion carries none, so it is unaffected).

## 7. Prerequisites and rollback considerations (remaining moves)

Already done (VERIFIED): A1 retarget (prod → master/no-autoDeploy); PR #6 merged with
green CI; staging on `da08fbe`; local work remote-backed on `integration/phase8h-9b`.

Remaining, in order — each REQUIRES ACTION/authorization, none performed here:

1. **Provider recovery check** (R7): one successful staging generation proves the 400 cleared.
2. **C4 re-run** (9B-3): generation + LLM revision→version on staging.
3. **C6 production promotion** (owner GO): manual deploy of the staging-verified `master`
   SHA only. Smoke: login, Companion, Studio generation, revision creating a version.
   Rollback: redeploy `524724f` (deploy `dep-dcj1cg3l550s73bcpoo0`) — code-only, no schema.
4. **Before any migration-bearing deploy:** Neon answers (§6) + downgrade/restore rehearsal
   on staging + production identity guard (R5). Migrations remain forward-only in practice;
   code rollback via redeploy does not roll back schema.
5. **Hygiene:** staging-DB plan decision before 2027-01-14 (R4); refresh+push local `master`
   or delete stale local ref; retire remote `feature/ai-studio-projects-foundation` once
   nothing references it (nothing does); rotate chat-shared GitHub/Render tokens (R: M0 S14);
   optionally enable staging autoDeploy (deploys latest green `master` — only with eyes open
   that staging would then track trunk tip immediately).

Rollback invariants: staging and production databases are separate; no staging action can
corrupt production data; every deploy in this topology is an explicit, recorded action
against a named SHA with a named previous deploy to return to.

## 8. What changed since the 2026-12-19 version of this document (4a2c78f)

| Then (reported) | Now (VERIFIED) |
|---|---|
| Prod: feature branch, `autoDeploy=yes` — push deploys prod | Prod: `master`, `autoDeploy=no` — push deploys nothing |
| Strategy A recommended, prerequisites unexecuted | Strategy A implemented (A1–A3 executed via PR #6 cycle) |
| No open PRs; 9A/9B commits on no remote | PR #6 merged (`da08fbe`); all work on remote `integration/phase8h-9b` |
| Staging live `5076fd8` | Staging live `da08fbe` (manual deploy, Phase 9B-3 C3) |
| Production promotion not yet attempted | Attempted per 9B-3; **halted at C5 by owner decision** pending provider recovery (R7) |

## 9. GO / NO-GO decision for Phase 9B-0

**GO — conditional, and largely already satisfied.** The 9B-0 builder-infrastructure
assessment exists (`216ccb3`) and was produced under this topology; the deployment-safety
preconditions it gated on are now met (trunk-gated topology live, PR/CI discipline proven
by the #6 cycle, staging deploy path proven). Conditions that remain in force:

1. **No migration-bearing production deploy** until §6 Neon answers + guard/rehearsal (R5/R6).
2. **Staging-DB decision before 2027-01-14** (R4) — before the next staging cycle that
   depends on that database's survival.
3. **Builder implementation phases** remain gated per 9B-1 on the C6 production promotion
   decision and the provider-recovery re-verification (9B-3 resume instruction).

**NO-GO remains for:** re-enabling production autoDeploy on any branch; deploying any SHA
to production that staging has not verified; and any production schema change until
condition 1 clears.

---

**Evidence index:** Git (`branch -vv`, `log --graph --all`, `ls-remote`, per-commit
subjects/parents, `merge-base --is-ancestor` ×9, tree-equality diffs) — all read-only,
2026-12-20. GitHub API (PR #6 merged w/ merge commit `da08fbe`, PR CI 50521065262,
master CI 50542371410, open PRs 0, keep-alive cron runs). Render API (both services'
branch/autoDeploy/live deploy+commit; staging Postgres expiry 2027-01-14T20:22:03Z).
No writes to any system; the only file changed is this document.
