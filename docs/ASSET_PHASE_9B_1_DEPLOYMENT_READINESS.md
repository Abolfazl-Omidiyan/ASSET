# ASSET — Phase 9B-1: Deployment Safety Readiness

**Date:** 2026-12-19 · **Classification:** VERIFIED · UNKNOWN · REQUIRES ACTION
**Scope:** Read-only re-verification and planning. No Render settings, deployments,
databases, DNS, Git history or application code were changed. No `.env` or credential
values were read. **Strategy A has NOT been executed.** This document is the execution
plan, waiting for explicit owner authorization.
**Inputs:** `docs/ASSET_DEPLOYMENT_SAFETY_DECISION.md` (M0.1), `docs/ASSET_BUILDER_INFRASTRUCTURE_ASSESSMENT.md` (9B-0),
`docs/ASSET_PROJECT_ENGINEERING_HANDOVER.md` (M0), live Git/GitHub/Render APIs (read-only).

---

## 1. Re-verified current state (2026-12-19)

### 1.1 Git (VERIFIED)

| Item | State |
|---|---|
| Working tree | Clean |
| Local `feature/ai-studio-projects-foundation` | `216ccb3` — **9 commits ahead** of remote (`524724f`): `437b26a`, `17685fe`, `c88d180` (8H), `93ca9bc` (9A), `cd26eef` (9B UI), `ce35f18` + `2e73095` + `4a2c78f` + `216ccb3` (docs) |
| Local `master` | `5076fd8`, **identical to remote** |
| Remote `docs/engineering-handover` | `ce35f18` — **exists on GitHub** (backed up) |
| **Local-only commits** | `2e73095`, `4a2c78f`, `216ccb3` — **on no remote branch** (verified by ancestry check against all remote-tracking refs) |
| CI | Latest: green ×3 on `master` (`5076fd8` newest); keep-alive/self-improve crons still failing as documented |

### 1.2 Render (VERIFIED)

| Item | State (unchanged since M0.1) |
|---|---|
| `ASSET` (production) | branch `feature/ai-studio-projects-foundation`, **autoDeploy=yes**, free plan, live `524724f` |
| `asset-staging` | branch `master`, autoDeploy=no, free plan, live `5076fd8` |
| `asset-staging-db` | free Postgres 16, no HA, 0 replicas, **expires 2027-01-14** |

## 2. Production Neon backup and recovery metadata (UNKNOWN)

- Production DB is **not on Render**; it is external (Neon per `docs/DEPLOY_RENDER.md:52`).
- No Neon API key or project access was provided; the connection string exists only as an
  environment variable (never read) and possibly as a GitHub secret referenced by the
  documented schema-drift workflow (`NEON_DATABASE_URL`, name only — `docs/DEPLOY_RENDER.md:234`;
  no such workflow exists in `.github/workflows/` today).
- **Backup posture, PITR availability, plan tier, storage/compute limits: UNKNOWN.**
  REQUIRES ACTION (owner, ~10 minutes in the Neon console): record — project/org id, plan
  tier, whether PITR/history is included, last successful backup/restore test, connection
  limit. Do not paste secrets; metadata only.

## 3. Staging PostgreSQL expiry (VERIFIED) and replacement options (planned)

Expiry: 2027-01-14 (VERIFIED via Render API). Options:

| Option | Steps | Cost | Trade-offs |
|---|---|---|---|
| **S1: Upgrade the existing free DB (RECOMMENDED)** | Render dashboard → `asset-staging-db` → change plan (e.g. Starter ~$7/mo) | ~$7/mo | Keeps hostname, users, data; no migration; expiry removed. Note: on free plan the instance is suspended at expiry — upgrade **before** the date |
| S2: New paid DB + dump/restore | Create paid Postgres; `pg_dump` free DB → restore → swap `DATABASE_URL` (staging guard requires `STAGING_EXPECTED_*` update too) | ~$7/mo + effort | More steps; only needed if plan upgrade is unavailable |
| S3: Recreate free (does NOT stop expiry) | Delete+recreate free DB resets the 30-day clock | $0 | Expires again; data loss on swap; not recommended for the acceptance environment |
| S4: Point staging at a second Neon project | Create Neon project; dump/restore; update env | Free tier possible | Consolidates externally; two vendors to manage |

## 4. Strategy A — exact implementation steps (planned; REQUIRES ACTION + AUTHORIZATION)

Order matters: **detach production from the feature branch before anything is pushed to it.**

**Step A1 — Retarget production (Render, no code involved)**
- `PATCH /v1/services/srv-dbag948m7kps738o7vfg` with `{"branch":"master","autoDeploy":"no"}` (or dashboard: Settings → Branch → `master`; Auto-Deploy → Off).
- Checkpoint 1: Render API shows `branch=master, autoDeploy=no`. **No deploy is triggered by this change.**
- Rollback: PATCH back to `feature/ai-studio-projects-foundation` / `yes` (restores old behavior; no deploy occurs on the PATCH itself).

**Step A2 — Preserve the three local-only doc commits (REQUIRES ACTION, 2 pushes)**
- Push `docs/engineering-handover` update: `git push github 216ccb3:refs/heads/docs/engineering-handover` (fast-forward: remote tip `ce35f18` is the parent). Zero deploy risk — no service tracks this branch.
- Checkpoint 2: `git ls-remote` shows `216ccb3`; all four doc commits are then remote-backed.
- Rollback: none needed (append-only branch).

**Step A3 — Integrate feature work into `master` via PR (CI-gated, staging-safe)**
- Push the feature branch content to a new remote branch (e.g. `integration/phase8h-9b`) — **not** to `feature/ai-studio-projects-foundation` (production no longer tracks it after A1, but keeping the habit clean avoids accidents).
- Open PR → CI runs automatically (pull_request trigger). Review: expect green (HEAD passes locally 533/533 and staging CI at `c88d180`); the PR also brings `93ca9bc`+`cd26eef` (9B UI, never CI-tested) under test for the first time — **its web/e2e results are the real gate here**.
- Merge to `master` only on green. Checkpoint 3: CI green on the merge commit.
- Rollback: revert commit on `master` (no auto-deploy anywhere; nothing deploys until step A5).

**Step A4 — Verify staging**
- Trigger staging deploy (`POST /v1/services/srv-dcgq4sq9lscs73dkvnm0/deploys`). Watch health (`/health`, `/health/ready`).
- Run the Phase 8H staging acceptance journey (generation, revision → version appears, restore, failure drill).
- Checkpoint 4: staging on the new `master` commit, acceptance pass, **and Alembic at head with no unexpected migration** (these commits carry none — verified `git show --stat`: only `apps/web/*` and docs).
- Rollback: redeploy previous staging commit (`dep-dcja1dmq1p3s73fohmt0` / `5076fd8`) via API.

**Step A5 — Promote production deliberately**
- Manual deploy of the same `master` commit to `ASSET` (API or dashboard). Boot-time migration guard: **none exists in production** — but this changeset has no migrations, so the migration risk is nil for this promotion; the guard (§6) still matters for the future.
- Checkpoint 5: production live commit = staging commit; smoke test on `assetaihub.ir` (login, Companion, Studio generation, a revision producing a **version** — the exact fix being shipped).
- Rollback: redeploy prior commit `524724f` via API. Code rollback is clean; schema untouched.

**Step A6 — Optional hygiene (can defer)**
- Delete the retired `feature/ai-studio-projects-foundation` remote branch (after confirming nothing references it — Render will no longer track it). Keep local until cleanup is agreed.
- Enable staging autoDeploy (`yes` on `asset-staging`) so staging always equals green `master`.
- Rotate the GitHub/Render tokens shared in chat.

## 5. Production deployment/migration risk register (planning-level)

| # | Risk | Class | Mitigation in this plan |
|---|---|---|---|
| PR1 | Push to feature branch deploys production mid-preparation | REQUIRES ACTION (avoid) | A1 removes the trigger **first**; until then, no push to that branch |
| PR2 | 9B UI commit (`cd26eef`) has never run CI | VERIFIED | A3 puts it under CI before any merge; web+e2e jobs are the gate |
| PR3 | Production boot-time migration with no identity guard | VERIFIED (structural) | Nil for this changeset (no migrations — VERIFIED via `git show --stat`); permanent fix = production guard mirroring `staging_guard.py`, scheduled after this phase |
| PR4 | Neon backup unknown → no restore path if promotion goes wrong at data level | UNKNOWN (§2) | This changeset does not touch schema/data; owner completes §2 before *any* future migration-bearing deploy |
| PR5 | Staging DB expiry mid-acceptance | VERIFIED (2027-01-14) | §3 S1 before the next staging acceptance cycle |
| PR6 | Staging/promotion divergence (environments on different branches) | VERIFIED | A1–A5 converge both onto `master` |
| PR7 | Rollback of a bad promotion | PARTIAL (code-only) | A5 rollback path (redeploy `524724f`); data rollback blocked by PR4 |
| PR8 | Keep-alive cron failing ~30% → cold production | VERIFIED | Not addressed here (free-plan limitation; documented in 9B-0 §5) |

## 6. Execution plan summary with gates

```
GATE 0 (owner): authorize this plan + complete §2 Neon metadata + decide §3 staging option
  → A1 retarget production (checkpoint 1)
  → A2 push docs branch (checkpoint 2)
  → A3 PR + CI + merge (checkpoint 3)
  → A4 staging deploy + acceptance (checkpoint 4)
  → A5 production deploy + smoke test (checkpoint 5)
  → A6 hygiene (optional)
```

Total changes: 1 Render service config change, 3 Git pushes, 1 PR merge, 2 manual deploys,
0 migrations, 0 code edits, 0 data changes.

## 7. Authorization status

- Everything in §4 is **REQUIRES ACTION** and requires the owner's explicit GO for Phase 9B-1
  execution (per the M0.1/9B-0 NO-GO-while-unauthorized rule). Nothing has been executed.
- Phase 9B implementation (builder skeleton) remains gated on checkpoints 1–3 per the 9B-0
  assessment.

---

**Evidence index:** Git ancestry (`merge-base --is-ancestor` against every remote-tracking
ref, 2026-12-19); `git show --stat` for `437b26a`/`17685fe`/`c88d180`/`cb7d326` (no migration
files); GitHub API (`actions/runs`, `ls-remote`); Render API (`/v1/services`, `/v1/services/{id}/deploys`,
`/v1/postgres` — `expiresAt 2027-01-14`, `highAvailabilityEnabled=false`, 0 replicas).
No writes to any system.
