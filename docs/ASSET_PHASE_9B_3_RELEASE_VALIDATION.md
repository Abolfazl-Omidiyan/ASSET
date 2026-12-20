# ASSET — Phase 9B-3: PR Integration and Release Validation

**Date:** 2026-12-20 · **Author:** Principal Release Engineer (9B-3)
**Classification:** VERIFIED · PARTIAL · UNKNOWN · BLOCKED
**Inputs:** `docs/ASSET_PHASE_9B_2_INTEGRATION_RECONCILIATION.md` (9B-2),
`docs/ASSET_DEPLOYMENT_SAFETY_DECISION.md` (M0.1), live GitHub/Render APIs (read-only
except the explicitly authorized merge + staging deploy below), live staging browser journey.

## Verdict

**C1–C3 PASS. C4 PARTIAL/BLOCKED (external provider). C5: owner decision = HALT.
C6 NOT EXECUTED.** Production remains on `524724f`; staging runs the merged tree
`da08fbe`. No migrations or database modifications were made at any point.
Production `autoDeploy` was verified `no` before and after every step and was never enabled.

---

## Pre-flight (all conditions re-verified before acting — ALL PASS)

Scripted check against live APIs, identical to the 9B-2 report:

| Check | Result |
|---|---|
| PR #6 open, head `fdf2106…`, base `master` | PASS |
| PR #6 `mergeable=true`, `mergeable_state=clean` | PASS |
| CI run 50521065262 (PR head) conclusion `success` | PASS |
| Production `ASSET`: branch=`master`, `autoDeploy=no`, live `524724f` (`dep-dcj1cg3l550s73bcpoo0`) | PASS |
| Staging `asset-staging`: branch=`master`, `autoDeploy=no`, live `5076fd8` (`dep-dcja1dmq1p3s73fohmt0`) | PASS |
| Remote `master` unchanged at `5076fd8` | PASS |

**Rollback commits confirmed before touching anything:** staging rollback target
`5076fd8` (deploy `dep-dcja1dmq1p3s73fohmt0`); production rollback target
`524724f` (deploy `dep-dcj1cg3l550s73bcpoo0`). Any condition differing from 9B-2 would
have stopped the phase — none did.

## C1 — Merge PR #6 (true merge commit) — PASS

- Merged via GitHub API `merge_method=merge` (no squash, no rebase).
- **Merge SHA: `da08fbe0372ded2c43f3ee4a8c83432fafc67d98`**
  parents `5076fd8` + `fdf2106` (verified via `git log -1 --pretty=%P` after fetch).
- Tree identity verified: `git diff da08fbe fdf2106` empty — the merge adds exactly the
  PR content (7 commits, 22 files: 17 web + 5 docs) and nothing else.
- Rollback (unused): `git revert da08fbe` on `master` pre-deploy; nothing auto-deploys.

## C2 — Master CI on merge SHA — PASS

- CI run **50542371410** on `da08fbe`: **completed / success**
  - API (pytest + Alembic on Postgres 16): success
  - Web (lint + typecheck + unit + e2e + build): success
  - Docker images build: success
- URL: https://github.com/Abolfazl-Omidiyan/ASSET/actions/runs/50542371410

## C3 — Manual staging deploy of exact SHA — PASS

- Triggered via Render API (`POST /v1/services/srv-dcgq4sq9lscs73dkvnm0/deploys`).
- **Deploy `dep-dcjfjgc0916s73aku8gg`: live at `da08fbe0372ded2c43f3ee4a8c83432fafc67d98`**
  (commit verified on the deploy record, not just branch HEAD).
- Rollback (unused): redeploy `5076fd8` to staging via Render API/dashboard.

## C4 — Studio journey on staging (new two-panel UI, browser-driven) — PARTIAL/BLOCKED

Account: pre-existing authorized staging acceptance account persisted in the browser
session from Phase 8H (no new production account; a staging-only 9B-3 account was also
created via normal signup for contingency and its local credential file deleted after use).

| Journey item | Result | Evidence |
|---|---|---|
| Create a project | **PASS** | UI "New Project" → `/ai-studio/32`; title auto-derived from first request ("Create a quiz with exactly 5 multiple-choice…") |
| Start a conversation | **PASS** | Composer send persists user message; history nav count 15→16 projects listed |
| Generate an artifact | **BLOCKED (external)** | 2/2 attempts fail in ~2s with provider **HTTP 400** (`AgentError: LLM provider error: Error code: 400`, staging log 2026-12-19T21:52Z, project 32). UI correctly renders the classified error (`unexpected_internal_error` text) with no false success and no linked module. Backend tree is identical to the runs that generated successfully earlier the same day (Phase 8H, ~15:00Z) — cause is provider-side (model/config/quota), not this changeset. Log record truncates at "Error code: 400" (provider body not captured) → exact provider reason **UNKNOWN**. |
| Open project history | **PASS** | Project 29: "Version history (2)" → v2 REVISION (CURRENT, JOB SUCCEEDED) + v1 INITIAL GENERATION |
| Switch projects | **PASS** | Nav switches 32 → 29 → 32 correctly; URL + conversation follow |
| Verify preview state | **PASS** | Ready: "Live preview / game application / V30" playable board (Round 1/5). Historical: "Historical preview / V29 / Viewing historical v1…" with v1's distinct title. Structure: raw artifact JSON view. Building/error states rendered for the failed generations. |
| Responsive/mobile | **PASS (PARTIAL depth)** | At 800px viewport the Chat/Preview toggle (`aria-pressed` group) switches panels correctly; fullscreen engages the fixed-overlay mode. No true device emulation was performed. |
| Errors and recovery | **PASS** | (a) Moderation: blocked prompt → "That request was flagged by content moderation and was not generated." (b) Provider error → safe generic message, resend possible. (c) Browser reload on project 29 → Live preview + Version history (4) restored from server. |
| Revision creates a new version, preserves previous | **BLOCKED (same provider 400) for LLM revision; PASS for restore-versioning** | LLM revision cannot run while the provider 400s. Server-side restore proven end-to-end in UI: Restore v1 → history (3), v3 "Restored from v1", live preview switched to v1 content; Restore v2 → history (4), v4 "Restored from v2" CURRENT, v1–v3 all preserved, banner "Version restored. The live preview has been refreshed." |

Phase rule applied: failed acceptance ⇒ stop. No production authorization was requested
as a formality; the decision was put to the owner with the evidence above.

## C5 — Production authorization — DECISION: HALT (owner, 2026-12-20)

Options presented: (1) halt and wait for provider recovery (recommended); (2) deploy
`da08fbe` to production now despite blocked generation; (3) investigate the 400 first.
**Owner chose (1) HALT.** Production therefore remains at `524724f`
(deploy `dep-dcj1cg3l550s73bcpoo0`, verified live at phase start and untouched since).

## C6 — Production deployment — NOT EXECUTED

No deploy was triggered. The exact SHA that *would* have been deployed is `da08fbe`
(verified on staging + CI). Production `autoDeploy` remains `no` (verified pre-flight;
never enabled). Rollback instructions, ready for whenever C6 is authorized:

1. Manual deploy trigger on `ASSET` (`srv-dbag948m7kps738o7vfg`) for commit `da08fbe`
   (or its then-current verified `master` successor — never a different SHA than the
   staging-verified one).
2. Smoke: site 200, login, Companion loads, Studio generation succeeds, a revision
   creates a **version** event (the exact Phase 8H fix being shipped).
3. Rollback on any failure: redeploy `524724f` via Render API/dashboard.
   Code-only rollback; this changeset carries no migrations.

## Remaining risks & required follow-ups

| # | Item | Class | Note |
|---|---|---|---|
| R1 | Provider HTTP 400 blocks all generation (staging verified; production code path identical) | BLOCKED (external) | Owner/provider-side: check model availability, quota/plan, request limits on the provider dashboard. Re-run C4 generation+revision on staging once healthy, then re-authorize C6. |
| R2 | Provider 4xx classification gap: HTTP 400 → `unexpected_internal_error` (no `provider_invalid_request`-style code; log body also truncated) | PARTIAL (code) | Small follow-up candidate: map provider 400/401/403 to a distinct safe category and log the provider error code/body (redacted). Not changed here (no code changes in 9B-3). |
| R3 | Production still runs `524724f` with the live revision-version defect | VERIFIED OPEN | Closed by the eventual C6 deploy of `da08fbe` (contains `437b26a`). |
| R4 | Staging DB (`asset-staging-db`, free) expires **2027-01-14** | VERIFIED, decision BLOCKED | 9B-1 §3 options S1–S4 still unactioned. |
| R5 | Neon backup/PITR metadata unknown | UNKNOWN | Blocks future migration-bearing prod deploys only. |
| R6 | No branch protection (plan); protection is procedural (`autoDeploy=no` + PRs) | PARTIAL | Mitigated while discipline holds; revisit on paid plan. |
| R7 | Credentials shared in chat during onboarding | PARTIAL | Rotation still outstanding (9B-1 A6). |
| R8 | New UI not yet exercised for *live generation* (provider masking) | PARTIAL | C4 re-run after R1 clears is the gate. |

## Exact resume instruction

When the provider returns healthy completions again (verify with one staging quiz
generation via API or UI): (1) re-run the two BLOCKED C4 items — generation on a fresh
project and an LLM revision creating a new version with previous versions preserved;
(2) obtain explicit owner authorization for C6; (3) deploy the staging-verified `master`
SHA to production manually and smoke-test per C6 above. Do not deploy any other SHA.
