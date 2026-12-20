# ASSET — Phase 9B-2: Integration Reconciliation

**Date:** 2026-12-20 · **Author:** Principal Git/DevOps Engineer (9B-2, fork session)
**Scope:** Read-only reconciliation assessment and this document only. No merges, pushes,
rebases, resets, deployments, Render setting changes, database changes, or application-code
changes were made. No `.env` or credential values were read. No result was taken from the
pre-existing documents without re-verification against live Git/GitHub/Render APIs.
**Classification:** VERIFIED · PARTIAL · UNKNOWN · BLOCKED
(`BLOCKED` = cannot proceed without an owner authorization or external fact;
the M0.1/9B-1 docs call the same state "REQUIRES ACTION".)

**Inputs read:** `docs/ASSET_PROJECT_ENGINEERING_HANDOVER.md` (M0, `ce35f18`+`2e73095`),
`docs/ASSET_DEPLOYMENT_SAFETY_DECISION.md` (M0.1, `4a2c78f`),
`docs/ASSET_BUILDER_INFRASTRUCTURE_ASSESSMENT.md` (9B-0, `216ccb3`, read in part),
`docs/ASSET_PHASE_9B_1_DEPLOYMENT_READINESS.md` (9B-1, `fdf2106`),
`docs/AI_STUDIO_BUILD_MODE_ARCHITECTURE.md` (9A, `93ca9bc`).

---

## 0. Executive verdict

**The integration is ready to merge, and the single authorization-gated action is:**
**merge PR #6 (`integration/phase8h-9b` → `master`) after owner GO.** Everything else in
Strategy A that the 9B-1 doc listed as pending has, in fact, already happened:

1. **Strategy A step A1 is already executed (VERIFIED, contradicts 9B-1 §7 "NOT executed"):**
   production `ASSET` now tracks branch `master` with `autoDeploy=no`. Pushing the feature
   branch no longer deploys anything. Risk R1 from M0.1/9B-1 is **closed**.
2. **PR #6 is already open** (`integration/phase8h-9b` → `master`, head `fdf2106`),
   `mergeable=true`, `mergeable_state=clean`, and its CI run **50521065262 is green on all
   three jobs** (API/Postgres, Web, Docker). The handover's "no open PRs" is stale.
3. **The merge is content-trivial and conflict-free (VERIFIED):** `master`'s tree is
   byte-identical to the merge-base `c88d180`; `git merge-tree --write-tree` exits 0 with
   no conflicted files. Merging adds exactly 7 commits / 22 files (web UI + docs), no
   backend, migration, Dockerfile, workflow, or `AGENTS.md` changes.

Remaining BLOCKED items do not block this merge (they block *future* migration-bearing
production deploys): Neon backup metadata (UNKNOWN), staging-DB expiry decision
(deadline 2027-01-14), token rotation. Safe sequence with checkpoints and rollbacks: §8.

---

## 1. Verified Git topology (2026-12-20, live)

### 1.1 Graph (ancestry verified with `merge-base --is-ancestor`, not assumed)

```
feature (local = github/integration/phase8h-9b = github/docs/engineering-handover = fdf2106)
  fdf2106 docs: Phase 9B-1 deployment readiness plan
  216ccb3 docs: Phase 9B-0 builder infrastructure assessment
  4a2c78f docs: M0.1 deployment safety decision
  2e73095 docs: Milestone 0 baseline update
  ce35f18 docs: engineering handover and orientation report
  cd26eef feat(studio): Phase 9B two-panel AI Studio workspace
  93ca9bc docs(studio): Phase 9A AI Studio build-mode architecture
  c88d180 ────────────┐  ← merge-base(feature, master) VERIFIED
  17685fe             │   5076fd8 (github/master) merge ─┐
  437b26a             │   0ebc7d0 (merge)                ├─ empty merges, tree == c88d180
                      └─ 524724f (github/feature…, production live) ── cb7d326, d870106…
```

| Ref | SHA | Notes |
|---|---|---|
| local `feature/ai-studio-projects-foundation` | `fdf2106` | Working tree clean at assessment start |
| `github/integration/phase8h-9b` | `fdf2106` | Identical tip — branch is fully backed up remotely |
| `github/docs/engineering-handover` | `fdf2106` | Same tip (both content and docs branches converged) |
| `github/feature/ai-studio-projects-foundation` | `524724f` | Stale; tracks nothing operationally now |
| `github/master` = local `master` | `5076fd8` | Staging live commit |
| `release/phase-2b-rc1` | `efa1a7f` | Unrelated line; untouched |

Divergence counts (VERIFIED): local feature vs `github/master` = **7 ahead / 3 behind** —
but the 3 "behind" commits (`ab941d6`, `0ebc7d0`, `5076fd8`) are empty merges whose tree
equals the merge-base tree, so there is **zero content divergence** (confirmed:
`git diff 5076fd8 c88d180` is empty, 0 files). The earlier "10 ahead of remote feature"
counts the same 8H commits that reached GitHub via `master`.

### 1.2 Corrections to prior documents (VERIFIED)

| Prior claim | Reality on 2026-12-20 |
|---|---|
| 9B-1: "Strategy A has NOT been executed" | **A1 executed**: prod `branch=master, autoDeploy=no` (Render API, §7). A2 also effectively done (docs commits are on two remote branches). |
| Handover §11.3: "Open pull requests: None" | **PR #6 open** (see §5). |
| Handover §11.2: `93ca9bc`/`cd26eef` "exist on no remote branch, never run in CI" | Both are ancestors of remote `integration/phase8h-9b`; the tree containing them passed PR CI run 50521065262 (all jobs green). The own-SHA runs for `cd26eef` are still 0 — explained in §5, not a gap. |
| Prompt header: "Local-only commits exist" | False for the five docs/UI commits — all ten intended commits are on the remote integration branch (§3). |
| M0.1 §2: production lacks `437b26a`/`17685fe`/`c88d180`, has `cb7d326` | **Still exact** (VERIFIED via graph). |

---

## 2. Exact changes: `cd26eef` and the documentation commits

### 2.1 `cd26eef` — Phase 9B two-panel AI Studio workspace (VERIFIED via `git show --stat`, name-only)

17 files, **all under `apps/web/`**, +2131/−1110. No backend, migration, Dockerfile,
workflow, or `apps/web/AGENTS.md` changes. No API-client changes (`lib/api.ts` untouched —
diff empty), so every endpoint/contract the UI calls is unchanged.

| File | Change |
|---|---|
| `app/ai-studio/[projectId]/page.tsx` | +1 line |
| `app/ai-studio/page.tsx` | Reworked project picker entry (160 lines changed) |
| `components/studio/AppEnvironment.tsx` | **New** (360): right-panel states (empty/building/ready/failed, refresh/fullscreen/structure) |
| `components/studio/ProjectHistoryNav.tsx` | **New** (104): in-workspace history navigation |
| `components/studio/StudioAgentPanel.tsx` | **New** (343): left chat panel extracted from workspace |
| `components/studio/StudioProjectLoader.tsx` | Rewritten container (340 changed): state/streaming/reconnect/restore wiring |
| `components/studio/StudioProjectPicker.tsx` | **Deleted** (138) — picker folded into routes/history nav |
| `components/studio/StudioWorkspace.tsx` | Slimmed composer (597 changed) |
| `components/studio/previewState.ts` | **New** (102): preview state machine (`derivePreviewState`, `buildingSteps`) |
| `components/studio/projectTitle.ts` | **New** (59): first-request title derivation |
| `__tests__/AIStudioPages.test.tsx`, `StudioWorkspace.test.tsx` | Updated |
| `__tests__/ProjectHistoryNav.test.tsx`, `previewState.test.ts` | **New** tests (62 + 131) |
| `__tests__/StudioProjectLoader.test.tsx` | Updated (93 changed) |
| `__tests__/StudioProjectPicker.test.tsx` | **Deleted** with the component |
| `e2e/ai-studio.spec.ts` | Rewritten against new panel structure (624 changed) |

### 2.2 Documentation commits (VERIFIED via `git show --stat` each)

| Commit | Picks up | Files |
|---|---|---|
| `93ca9bc` | Phase 9A architecture proposal | `docs/AI_STUDIO_BUILD_MODE_ARCHITECTURE.md` |
| `ce35f18` | M0 handover | `docs/ASSET_PROJECT_ENGINEERING_HANDOVER.md` (710 lines) |
| `2e73095` | M0 baseline update | same file (+71/−…) |
| `4a2c78f` | M0.1 safety decision | `docs/ASSET_DEPLOYMENT_SAFETY_DECISION.md` |
| `216ccb3` | 9B-0 infra assessment | `docs/ASSET_BUILDER_INFRASTRUCTURE_ASSESSMENT.md` |
| `fdf2106` | 9B-1 readiness plan | `docs/ASSET_PHASE_9B_1_DEPLOYMENT_READINESS.md` |

All five post-`cd26eef` commits are docs-only. Nothing in the PR diff touches
`apps/api/**`, Alembic, Dockerfiles, or CI workflows (VERIFIED:
`git diff --name-only github/master...github/integration/phase8h-9b` filtered = empty;
22 files total = 17 web + 5 docs).

---

## 3. Does `integration/phase8h-9b` contain all intended commits? — VERIFIED yes

Ancestry checked individually (`merge-base --is-ancestor <c> github/integration/phase8h-9b`,
exit 0 for every one):

`437b26a` ✓ · `17685fe` ✓ · `c88d180` ✓ · `93ca9bc` ✓ · `cd26eef` ✓ · `ce35f18` ✓ ·
`2e73095` ✓ · `4a2c78f` ✓ · `216ccb3` ✓ · `fdf2106` ✓ (tip)

The branch tip equals local `feature` HEAD, so the integration branch is a complete,
remote-backed copy of the intended work. PR #6's commit count (7: `93ca9bc`…`fdf2106`)
matches `rev-list github/master..github/integration/phase8h-9b` exactly.

---

## 4. Conflicts with `github/master` and their impact

**No conflicts exist (VERIFIED).** Evidence:
- `merge-base(github/master, github/integration/phase8h-9b)` = `c88d180`.
- Tree of `github/master` (`5076fd8`) is identical to tree of `c88d180` (empty diff):
  master's three extra commits are merge commits with no content of their own.
- `git merge-tree --write-tree github/master github/integration/phase8h-9b` → exit 0,
  no conflicted files (dry run; no working-tree or ref changes made).
- GitHub agrees: PR #6 `mergeable=true`, `mergeable_state=clean`.

**Impact if merged as-is:** `master` gains the 7 commits; the resulting tree equals
`fdf2106`'s tree. Content impact is limited to the 22 PR files (web UI + docs).
There is no API, schema, or migration impact, so staging/production boot-time
`alembic upgrade head` is a no-op for this change (head unchanged: verified no
alembic files in diff; head revision still the pre-existing one).

Residual integration risks are procedural, not textual: (a) `master` moving before merge
(any new push re-runs this analysis — recheck `mergeable_state` at merge time);
(b) the three empty merges on master make first-parent history noisy but harmless;
(c) after merge, local `feature` remains diverged from new `master` by those merge
commits — harmless while nothing tracks the feature branch, but it must not be
fast-forward-pushed later without re-reconciliation (see §8, checkpoint C6).

Classification: conflict risk **VERIFIED none**; procedural drift risk **PARTIAL**
(controlled by the §8 sequence).

---

## 5. CI status and tests required before integration

### 5.1 Verified CI state (GitHub API, read-only)

| Scope | Run | Result |
|---|---|---|
| PR #6 head `fdf2106` (contains `cd26eef` tree) | **50521065262** (`pull_request`, branch `integration/phase8h-9b`) | **API (pytest + Alembic on Postgres) ✓ · Web (lint+typecheck+test+e2e+build) ✓ · Docker ✓ — all success** |
| `cd26eef` own SHA | — | 0 runs. Expected: branch pushes don't trigger `ci.yml` (pushes to `main`/`master` + PRs only). Coverage exists via the PR run on its descendant — the exact tree that would merge. |
| `master` @ `5076fd8` | 50503449080 (CI, push) | success |
| `master` cron noise | 50523042678 `Keep Render awake` | failure — unrelated scheduled workflow; not a merge gate |
| Open PRs | #6 only | `mergeable=true`, `mergeable_state=clean` |

### 5.2 Tests required before integration — discharge status

Every gate `ci.yml` defines has **already run green on the exact PR head tree**:
full backend suite on Postgres 16 + `alembic upgrade head` + `alembic check` (unchanged
by this PR but re-proven), web lint/typecheck/unit/e2e/build, three Docker image builds.
**No additional pre-merge test run is required (VERIFIED).** Post-merge, the push to
`master` re-runs the same CI on the merge commit — that run is checkpoint C2 in §8.
Known limitations carried knowingly (not regressions of this PR): e2e mocks all API calls
(no real provider/Postgres-on-Render coverage anywhere in CI — pre-existing, M0 §12.3);
PR CI retries=1 in CI mode.

---

## 6. Phase 9B UI (`cd26eef`) — compatibility & regression review

Classification: **VERIFIED compatible, no regressions detected in available evidence.**

- **Contract preservation (VERIFIED):** `lib/api.ts` untouched by the commit; the loader
  calls the same endpoint set as before (`studio.project/messages/streamMessage/createProject/
  updateProject/versions/restoreVersion/activeJob`, `content.get`). No backend files changed,
  so server contracts are identical by construction.
- **Architecture fit (VERIFIED against 9A §5.5 / M0 §4.3):** the two-panel split
  (agent/history left, preview right) matches the 9A target layout; `previewState.ts`
  derives building/ready/failed from real job events (no fake percentages — asserted in the
  rewritten e2e); `preview_ready` still gates the preview; reload-reconnect via
  `jobs/active` + `Last-Event-ID` retained in the loader. The right panel still renders
  artifacts through `ArtifactRenderer` (unchanged file) — iframe preview remains future
  work, exactly as 9A phases it (9C).
- **Deletions assessed:** `StudioProjectPicker.tsx` removed, but route
  `app/ai-studio/page.tsx` was reworked in the same commit and its tests updated
  (`AIStudioPages.test.tsx`); picker test file deleted with the component. Project-list
  behaviour is covered by the updated page/loader tests + green web CI job.
- **Regression evidence:** PR CI web job (unit + Playwright e2e + build) green on the
  merged tree; backend untouched so API suites are unaffected (and also green).
- **Residual PARTIAL:** the new UI has never run against a live staging backend (e2e is
  fully mocked). First live exercise is the post-merge staging deploy in §8 (checkpoint
  C3) — treat that as the acceptance gate for the UI, not CI.

---

## 7. Production protections & staging readiness (VERIFIED via Render API, read-only)

| Item | State |
|---|---|
| Production `ASSET` | branch **`master`**, **`autoDeploy=no`** — Strategy A A1 already executed. Live deploy still `dep-dcj1cg3l550s73bcpoo0` at `524724f` (retargeting does not redeploy). Pushes to any branch now deploy **nothing** automatically. |
| Staging `asset-staging` | branch `master`, `autoDeploy=no`. Live `dep-dcja1dmq1p3s73fohmt0` at `5076fd8`. Manual/API deploy required — by design. |
| `asset-staging-db` | free Postgres, **expires 2027-01-14T20:22:03Z (VERIFIED)**. Deadline risk stands (decision S1–S4 in 9B-1 §3 still open). |
| Branch protection | Still unavailable on this plan (M0 §11.3) — **PARTIAL** protection: compensated by `autoDeploy=no` + PR-only merge discipline, not by GitHub enforcement. |
| Neon (production DB) | Metadata/backup/PITR posture **UNKNOWN** (unchanged). Blocks future migration-bearing production deploys; does not block this no-migration merge/promotion. |
| Tokens shared in chat | Rotation still outstanding (process item, 9B-1 A6) — **PARTIAL**. |

Staging readiness for the merged tree: **VERIFIED ready** — staging already runs the
identical backend tree (`5076fd8` ≡ `c88d180` content); the merge changes only web/docs.
The one genuinely new behaviour to validate on staging is the redesigned UI (§6 residual).

---

## 8. Safe integration sequence (checkpoints + rollback) — REQUIRES OWNER GO

Preconditions already satisfied (verified above): A1 executed; PR #6 open with green CI;
conflict-free merge; no-migration changeset. **Next section is the exact action requiring
authorization (§9).** Nothing below was executed in this assessment.

```
GO (owner) ──► C1 merge PR #6 (merge commit, no squash/rebase)
                 └─ checkpoint: master tip == merge commit; tree == fdf2106 tree
                 └─ rollback: git revert <merge> on master (pre-deploy); nothing auto-deploys
             ──► C2 watch CI on master push (all 3 jobs green)
                 └─ rollback: none needed unless red → investigate before any deploy
             ──► C3 manual staging deploy of master tip (Render API/dashboard)
                 └─ checkpoint: health 200; Phase 8H journey re-run (generate → revision → VERSION appears → restore);
                                new two-panel UI exercised live (create/open project, preview, history, fullscreen, mobile toggle)
                 └─ rollback: redeploy dep-dcja1dmq1p3s73fohmt0 (5076fd8) via API
             ──► C4 manual production deploy of the SAME master SHA
                 └─ checkpoint: assetaihub.ir smoke (login, Companion, Studio generation, revision creating a version)
                 └─ rollback: redeploy 524724f (dep-dcj1cg3l550s73bcpoo0) via API — code-only, schema untouched
             ──► C5 hygiene (separate decisions): staging DB plan before 2027-01-14 ·
                                Neon backup metadata · token rotation · retire remote feature branch
             ──► C6 branch hygiene: after merge, local feature is superseded — do NOT push it
                                (it would re-diverge); future work branches from master
```

Notes: use a **true merge commit** for PR #6 (matches all prior merges here; keeps the
empty-merge history pattern and full ancestry). Do not squash (would orphan the
already-pushed integration/docs refs' history). No step in C1–C4 touches schema or data.

---

## 9. Exact next action requiring authorization

> **Owner authorization to merge PR #6 (`integration/phase8h-9b` → `master`, head `fdf2106`)
> via merge commit, followed by checkpoints C2–C4 in §8.**

Stopped here per instructions: no merge, push, deploy, or settings change was performed.
Everything upstream of that button — ancestry, containment, conflict-freeness, CI greenness,
UI compatibility, and production protection — is verified above.

### Findings index

| # | Finding | Class |
|---|---|---|
| F1 | Feature/integration/docs refs all at `fdf2106`; all 10 intended commits contained | VERIFIED |
| F2 | `cd26eef` is web-only (17 files); zero backend/migration/infra changes; `api.ts` untouched | VERIFIED |
| F3 | Doc commits `ce35f18`…`fdf2106` are docs-only | VERIFIED |
| F4 | `master` tree == merge-base tree; merge-tree dry run clean; PR `mergeable=true/clean` | VERIFIED |
| F5 | PR CI run 50521065262 green (API/PG + Web + Docker) on exact head tree | VERIFIED |
| F6 | Production retargeted to `master`, `autoDeploy=no` (A1 done; 9B-1 doc stale) | VERIFIED |
| F7 | Live deploys: prod `524724f`, staging `5076fd8` | VERIFIED |
| F8 | Staging DB expires 2027-01-14; decision still open | VERIFIED (fact) / BLOCKED (decision) |
| F9 | New UI never exercised against live backend; first live test is C3 staging deploy | PARTIAL |
| F10 | Neon backup/PITR/plan metadata | UNKNOWN |
| F11 | Branch protection unavailable (plan); protection is procedural | PARTIAL |
| F12 | Merge of PR #6 + subsequent deploys | BLOCKED — owner GO required (§9) |

**Evidence:** local Git (`log --graph`, `merge-base --is-ancestor` ×10, `show --stat`,
`diff` name-only/tree-equality, `merge-tree --write-tree` dry run — working tree untouched);
GitHub API (PR #6, runs 50521065262/50503449080/50501926758/50523042678, jobs);
Render API (service branch/autoDeploy/suspended, live deploys, Postgres expiry).
No writes to any system; this document is the only file created (left uncommitted
for the original session to land on its branch).
