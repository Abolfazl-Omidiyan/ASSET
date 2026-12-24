# ASSET — Phase 9C-5E Phase 4/5: Controlled Live Validation Results

**Date:** 2026-12-22 · **Authorization:** owner-approved Phase 4, Test B
Option B (deterministic local; LLM agent NOT enabled; no env changes) ·
**Budget spent: $0**

## Final verdict: **B — CONDITIONAL PASS (owner-only staging pilot may continue)**

Test A proved the new pinned-lockfile `npm ci` path end-to-end live.
Test B proved deterministic pre-dispatch rejection at the exact deployed
tree. Production untouched; no access broadened. The conditions are the
standing 9C-5D §6 pilot boundaries — this verdict does not extend them.

---

## 1. Release lineage (PR / merge / deployment)

| Item | Value |
|---|---|
| PR | #16 https://github.com/Abolfazl-Omidiyan/ASSET/pull/16 |
| Head SHA (CI-green) | `e6825acc290655e04c21242536b412795194a659` |
| CI | run `50882882278` completed/success (API, Web, Docker) |
| Master merge commit | **`7f36c786b487815c2b3eb50f5a3109b140d5d9c4`** |
| Staging deployment | `dep-dcko9ktbedkc73fu5uc0` → live at `7f36c78…` (`autoDeploy=no`) |
| Production | `b868f2f` live, `autoDeploy=no`, zero builder env keys (unchanged) |

## 2. Test A — benign live build (exactly one job)

- Disposable staging account/project 45 (`kind=app`, created for this test;
  credentials held in-process only and deleted after — verified removed).
- Prompt: template quiz (approved dependencies only).
- **Job `sj_255bc15a43c44dc7bbf5`: succeeded in 71.8s**, executor
  `github-actions`, SSE events incl. `build` + `preview_ready`.
- **Workflow run `51005445549`**: `completed/success`, head
  **`7f36c786b487…`** (exact deployed SHA), created 2026-12-22T07:58:10Z.
- **`npm ci` live evidence:** install step executed
  `npm ci --ignore-scripts --no-audit --no-fund …` → `added 26 packages in 2s`
  (platform-filtered subset of the 72 locked tarballs).
- **Artifact** (`build-output`, id 17524602297, 69021 bytes): entries
  `dist/index.html`, `dist/assets/*.css`, `dist/assets/*.js`, `result.json`.
  `result.json`: `ok:true`, phase `smoke`, smoke
  `{index_html:true, js_asset:true}`, **adversarial checks all true**
  (`sudo_denied`, `runtime_token_unavailable`, `metadata_blocked`,
  `egress_blocked`). Server accepted it under the R5 binding (success
  requires all-true adversarial evidence).
- **Persistence:** version 1 persisted (`version_id=4` staging sequence),
  `artifact_key=3bd5ba816489e81c03cdbced30a77a36d8483abb2c38f292fc0de7c89cd8251d`,
  preview ref `preview://projects/45/versions/1`; versions list `[1]` with
  artifact key present.

## 3. Test B — adversarial dependency fixture (Option B, deterministic)

**Live-API limitation (explicit, per authorization):** staging runs the stub
agent (no `STUDIO_BUILDER_AGENT` env) and the public API has no app-file
upload path, so a tampered `package.json` cannot be submitted
deterministically through the live API without an env change. The owner
authorized Option B instead: fixture executed against the **exact deployed
tree** (`git worktree` detached at `7f36c786…`; code diff vs deployed tree
verified empty for `apps/` + `.github/`), no LLM agent, no env modification,
no code changes, no new infrastructure.

Fixture results (policy + executor choke point, counting transport):

| Case | Result |
|---|---|
| A1 `react: https://evil.example/react.tgz` | rejected `invalid_files` — non-registry-semver spec |
| A2 lockfile `resolved: https://evil.example/…` | rejected `invalid_files` — off-registry resolved URL |
| A3 `react: git+https://evil.example/repo.git` | rejected `invalid_files` — non-registry-semver spec |
| B executor choke (`GitHubActionsExecutor.execute`) | rejected `invalid_files`, **transport_calls = 0** (no bundle, no dispatch, no API call) |
| C benign template control | policy PASS |

Corroboration: `pytest -k "policy or choke or posture"` in the same detached
tree — **7 passed, exit 0**. Overall fixture harness: `TESTB_OVERALL: PASS`.

**DNS/network evidence (sanitized):** rejection occurs server-side before
bundle creation; because zero transport calls were made and no runner was
allocated, the rejected dependency generated **no DNS query and no network
traffic of any kind**. Inventory correlation below confirms no run exists
for the fixture.

## 4. Workflow inventory before/after

| Point | Total `builder-build.yml` runs | Newest run |
|---|---|---|
| Before Test A (preflight + re-read) | 14 | `50879305709` (9C-5C, `eac7eaf`) |
| After Test A | 15 | **`51005445549` (Test A, `7f36c78`, success)** |
| After Test B | **15 (unchanged)** | unchanged — fixture allocated no runner ✔ |

## 5. Production / staging isolation (final re-verification)

- **Production:** live `b868f2f`, `autoDeploy=no`; env-vars check: **zero**
  builder-related keys. No deploy/config call touched production.
- **Staging:** live `7f36c786…`, `autoDeploy=no`; builder config unchanged
  and still restricted to the owner-only conditional pilot
  (`executor=github-actions`, `github_enabled=true`, token + bundle secret
  present as booleans only; sandbox/agent keys unset → defaults). No env
  variables were modified in Phase 4 (Option B), no LLM agent enabled.
- **Spend: $0.** One GitHub-hosted builder run (Test A) inside the existing
  free allowance; no billing enabled, no paid resources, no payment method.

## 6. Remaining security limitations (unchanged, stated plainly)

1. Install-phase DNS port 53 remains generally allowed at the firewall
   (runner stub-resolver forwarding); containment now rests on the
   server-side policy removing every attacker-controlled query driver
   (validated spec + lockfile) and `--ignore-scripts` keeping dependency
   code out of the install phase. A filtering resolver / hosts-pinned
   DNS-deny install remains the named future hardening (9C-5D §3.2),
   requiring its own live-validation gate.
2. Test B was **not** exercised through the live staging API (Option B and
   the stub-agent limitation in §3). A live prompt-driventamper attempt
   remains unproven; the deterministic proof is at the identical code tree.
3. GitHub-hosted runners share kernel/host infrastructure with other
   tenants — a strong containment boundary, not a proven multi-tenant
   security boundary (9C-5B R1 / 9C-5D §1.5).
4. Build-phase dependency code executes as `builder` by design (vite/tsc
   loading plugins/imports) under deny-all egress including DNS; output
   integrity rests on pinned, integrity-checked inputs.
5. Free-tier compute pool is shared with CI; exact remaining balance is
   UNKNOWN (hard stop guarantees $0, never an overage bill).
6. Running-job cancellation remains queued-only (known limitation since
   9C-3); workflow timeout is the backstop for in-flight runs.

## 7. Decision

**Verdict B (CONDITIONAL PASS).** The conditional staging pilot may continue
under 9C-5D §6 boundaries. Broader access remains unjustified until at least
the §6.1/§6.2 items are addressed.

---

**Evidence:** §1–5 values recorded this run (job/run/artifact IDs, run-log
`npm ci` line, fixture stdout, inventory reads, Render env-var presence
booleans). Docs-only local commits since deployment; nothing pushed,
merged, or deployed in Phase 4 beyond the authorized single Test A job.
