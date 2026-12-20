# ASSET — Phase 9B-1: Deployment Safety Readiness (re-verification)

**Date:** 2026-12-20 (supersedes the 2026-12-19 version at `fdf2106`, retained in Git
history; Strategy A has since been executed through PR #6 — see §3)
**Classification:** VERIFIED · UNKNOWN · REQUIRES ACTION
**Scope:** Read-only re-verification and planning. No Render settings, deployments,
databases, DNS, Git history, pushes, merges, or code were changed. No `.env` or
credential/environment values read. `apps/web/AGENTS.md` verified unmodified.
**Inputs:** `docs/ASSET_DEPLOYMENT_SAFETY_DECISION.md` (M0.1, re-verified same day),
`docs/ASSET_BUILDER_INFRASTRUCTURE_ASSESSMENT.md` (9B-0, re-verified same day),
`docs/ASSET_PROJECT_ENGINEERING_HANDOVER.md` (M0), live Git/GitHub/Render APIs (read-only).

---

## 1. Git state re-verified (VERIFIED, 2026-12-20)

| Item | State |
|---|---|
| Branch / HEAD | `feature/ai-studio-projects-foundation` @ `fdf2106` |
| Working tree | **Not clean**: 2 modified docs (`ASSET_BUILDER_INFRASTRUCTURE_ASSESSMENT.md`, `ASSET_DEPLOYMENT_SAFETY_DECISION.md` — the 2026-12-20 re-verifications) + 2 untracked docs (`ASSET_PHASE_9B_2_INTEGRATION_RECONCILIATION.md`, `ASSET_PHASE_9B_3_RELEASE_VALIDATION.md`). All four are Phase 9B assessment artifacts from the fork lineage — **must be preserved** (§4). Nothing else modified; `AGENTS.md` clean. |
| `github/master` | `da08fbe` (PR #6 merge, 2026-12-20) — **contains `fdf2106` and every doc commit** (`ce35f18`, `2e73095`, `4a2c78f`, `216ccb3`, `fdf2106`, plus `cd26eef`, `93ca9bc` — ancestry-checked individually, all ✓) |
| Local `master` | `5076fd8`, **behind remote by 8** — stale pointer, harmless (nothing tracks local refs) |
| Remote branches | `integration/phase8h-9b` = `docs/engineering-handover` = `fdf2106`; remote `feature/…` = `524724f` (stale, tracked by nothing); `release/phase-2b-rc1` untouched |
| Divergence | Local HEAD vs `github/master`: **0 ahead / 4 behind** (the 3 empty Phase 8H merges + `da08fbe`). Content divergence: none — `da08fbe` tree == `fdf2106` tree. |
| Open PRs | **0**. Latest master CI: `50542371410` @ `da08fbe` success. Keep-alive cron on `da08fbe`: mixed success/failure (not a gate). |

The original "four local documentation commits at risk" problem is **already resolved**
for `ce35f18…fdf2106` (merged to master via PR #6). The at-risk set today is the four
uncommitted docs in the working tree (§4).

## 2. Render configuration re-verified (VERIFIED, read-only API)

| Service | Branch | autoDeploy | Live deploy | Live commit |
|---|---|---|---|---|
| `ASSET` (production) | `master` | **`no`** | `dep-dcj1cg3l550s73bcpoo0` | `524724f4329e` |
| `asset-staging` | `master` | **`no`** | `dep-dcjfjgc0916s73aku8gg` | `da08fbe0372d` |
| `asset-staging-db` | — | — | free Postgres, **expires 2027-01-14T20:22:03Z**, status available | — |

Plan tier fields were inconsistent across API payload shapes this pass (**PARTIAL** —
free tier per M0/9B-0 evidence; not re-evidenced here). No disks/object storage/workers
exist. No setting was changed by this assessment; both services remain not-suspended.

## 3. Strategy A — exact steps, current disposition

| Step | Content | Disposition |
|---|---|---|
| A1 | Retarget production to `master`, `autoDeploy=no` | **DONE (VERIFIED)** — executed after the original 9B-1 doc; prod currently `master`/`no`, live commit unchanged by the retarget itself |
| A2 | Back up local-only doc commits to a remote docs branch | **DONE (exceeded)** — docs commits reached `integration/phase8h-9b` + `docs/engineering-handover` remotes, then merged |
| A3 | PR integration → CI → merge | **DONE** — PR #6 merged as `da08fbe` (true merge commit); PR CI 50521065262 green; master CI 50542371410 green |
| A4 | Manual staging deploy + acceptance | **DONE with caveat** — staging live at `da08fbe`; acceptance PARTIAL: UI/history/restore/error/recovery PASS, live generation BLOCKED by provider HTTP 400 (9B-3 C4) |
| A5 | Manual production deploy of same SHA | **PENDING — halted by owner decision** (9B-3 C5) until provider recovers and C4 generation items pass; then explicit GO per 9B-3 resume instruction |
| A6 | Hygiene | **PENDING** — staging-DB decision (deadline 2027-01-14), Neon metadata (§5), token rotation, retire stale remote feature branch + refresh stale local `master`, optional staging autoDeploy (only deliberately) |

## 4. Preserving and integrating the remaining local documentation (REQUIRES ACTION)

Current at-risk set (all Phase 9B assessment artifacts, none on any remote):
`ASSET_PHASE_9B_2_INTEGRATION_RECONCILIATION.md` (untracked),
`ASSET_PHASE_9B_3_RELEASE_VALIDATION.md` (untracked),
`ASSET_DEPLOYMENT_SAFETY_DECISION.md` (modified),
`ASSET_BUILDER_INFRASTRUCTURE_ASSESSMENT.md` (modified), and this document.

Safest integration path (plan only — not executed here):
1. **Coordinate first (REQUIRES ACTION):** a parallel/original session owns this repo's
   mainline work. Before committing, confirm it is not mid-edit on the same docs;
   committing from a fork without coordination risks divergent doc commits.
2. Commit the four files on a **docs-only branch** based on current `github/master`
   (`da08fbe`) — e.g. reuse `docs/engineering-handover` fast-forwarded to `da08fbe`,
   or a fresh `docs/phase-9b-assessments` branch. **Never** commit them directly to
   `master`, and never push to `feature/ai-studio-projects-foundation` (stale ref;
   although nothing deploys from it now, keeping the habit clean avoids accidents).
3. Push that docs branch (deploy-safe: no service tracks it, autoDeploy off everywhere),
   open a docs-only PR → CI runs (no-op for docs, still proves the gate) → merge commit.
4. Checkpoint: `git ls-remote` shows all four files on `master` via the merge; working
   tree clean. Rollback: revert the docs merge commit (docs-only, zero runtime effect).
5. Refresh stale local refs in the same step (`git fetch`, fast-forward local `master`
   to `da08fbe`+) so nobody acts on the stale `5076fd8` pointer.

## 5. Production Neon metadata / backup (UNKNOWN)

Re-verified limits of knowledge: production DB is external PostgreSQL; repo docs name
only "Neon, Supabase or equivalent" (`docs/DEPLOY_RENDER.md:10,52,143`); **no workflow
file references any Neon secret/key** (grep of `.github/` — empty; a `NEON_DATABASE_URL`
name appears in docs prose only). No access was used or sought; no DB connection was made.
**UNKNOWN — owner to record (metadata only, ~10 min in Neon console):** vendor/project,
plan tier, storage/compute/connection limits, PITR/backup inclusion + retention,
last restore-test date. Until answered: no migration-bearing production deploy
(the pending `da08fbe` promotion has none — unaffected). For reference, Render's own
paid Postgres offers PITR (3 days Hobby / 7 days Pro+) per pricing docs — irrelevant
until the production vendor is confirmed.

## 6. Staging PostgreSQL expiry (VERIFIED date; decision REQUIRES ACTION)

`asset-staging-db` (free, 1GB cap, no backups/pooling on free tier per Render docs)
**expires 2027-01-14T20:22:03Z**, with a 14-day post-expiry grace before deletion
(Render free-Postgres docs). Options, cheapest first:
- **S1 (recommended): upgrade the existing DB in place** — paid Postgres from
  $6/mo (`0.1c-256mb`, 256MB RAM/100 conn) or $19/mo (`0.5c-1g`) per current Render
  pricing; keeps hostname/data, removes expiry. Do before 2027-01-14.
- S2: create paid DB + dump/restore + swap `DATABASE_URL` (and staging-guard expected
  identity values) — more moving parts, only if S1 unavailable.
- S3: recreate free — resets the 30-day clock only; data loss on swap; not recommended.
- S4: second Neon project for staging — viable consolidation, vendor count +1.

## 7. Production deployment & migration risk register

| # | Risk | Class | Mitigation in this plan |
|---|---|---|---|
| PR1 | Accidental production deploy via push | VERIFIED RESOLVED | `autoDeploy=no` both services + both track `master` (§2); pushes deploy nothing |
| PR2 | Production promotes an unverified SHA | VERIFIED (controlled) | A5 gated on staging-verified SHA + explicit owner GO (9B-3 C5/C6) |
| PR3 | Boot-time migration against wrong/unverified DB (no prod identity guard) | **REQUIRES ACTION** before any migration-bearing deploy | Nil for pending `da08fbe` (no migrations — verified). Add prod guard mirroring `staging_guard.py` + rehearsal (§5) |
| PR4 | Neon backup/restore unknown → no data-level rollback | UNKNOWN | Owner metadata (§5); code rollback remains available (redeploy prior SHA) |
| PR5 | Staging DB expiry mid-cycle (2027-01-14) | REQUIRES ACTION | §6 S1 before deadline |
| PR6 | Fork/parallel-session doc divergence (§4) | REQUIRES ACTION (coordination) | Docs-branch-only landing path; no direct commits to mainline refs |
| PR7 | Provider HTTP 400 blocks C4 re-verification and hence A5 | VERIFIED (external) | Owner provider-dashboard check; resume per 9B-3 |
| PR8 | Stale refs (`master` local behind 8, remote feature stale) mislead a future operator | PARTIAL | §4 step 5 refresh + §8 hygiene |
| PR9 | Keep-alive cron flakiness → cold prod/staging | VERIFIED (known) | Free-tier limitation; paid plans fix (out of scope here) |

## 8. Execution plan (remaining steps; checkpoints + rollback)

```
GATE 0 (owner): authorize §4 docs landing + §6 S1 DB decision + §5 Neon metadata
  → D1 commit 4 docs on docs branch off da08fbe, push docs branch only
       checkpoint: ls-remote shows docs; tree clean locally
       rollback: delete docs branch (nothing merged/deployed yet)
  → D2 docs PR → CI → merge commit
       checkpoint: master contains all four files; CI green (docs-only expected)
       rollback: revert docs merge (zero runtime effect)
  → P1 provider health probe (one staging generation; 9B-3 C4 re-run: generation + LLM revision→version)
       checkpoint: both succeed on staging at current master SHA
       halt: if 400 persists → stop; do not proceed to P2
  → P2 (separate GO) manual production deploy of staging-verified SHA + smoke (9B-3 C6)
       checkpoint: prod live == verified SHA; revision creates a version
       rollback: redeploy 524724f (dep-dcj1cg3l550s73bcpoo0)
  → H1 hygiene when ready: staging DB S1 before 2027-01-14 · prod migration guard +
       downgrade rehearsal (before any migration-bearing deploy) · token rotation ·
       retire stale remote feature branch · refresh local refs
```

Total remaining change surface for D1–D2: 4 docs, 0 code, 0 migrations, 0 settings.
P2 and H1 each require their own explicit authorization.

## 9. Authorization status

**STOP — awaiting explicit authorization.** This re-verification changed nothing.
The next executable step is D1 (§8), which requires: (a) owner GO, and (b) coordination
confirmation with the original session per §4 step 1. Phase 9B implementation
(builder/UI beyond what exists) remains gated on D1–D2, P1, and the 9B-3 C5/C6 decisions.

---

**Evidence index:** Git (`status -sb`, `branch -vv`, `log --graph --all`, `ls-remote`,
per-commit ancestry vs `github/master`, ahead/behind counts) 2026-12-20; Render API
(services branch/autoDeploy/live deploy+commit, Postgres expiry) — read-only;
GitHub API (open PRs 0, master runs incl. keep-alive noise); `.github/` grep for Neon
references (none); `docs/DEPLOY_RENDER.md` Neon mentions (lines cited).
No writes to any system other than this document (left uncommitted for the owning session).
