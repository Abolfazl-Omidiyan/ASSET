# ASSET — Phase 9C-5A.1: GitHub Actions Executor Security Audit

**Date:** 2026-12-20 · **Subject:** `feature/phase-9c3-real-builder` @ `cb73cb6`
(`github_executor.py`, `builder-build.yml`, bundle endpoint, artifact validation)
**Classification:** PASS · FAIL · BLOCKED · UNKNOWN (per finding)
**Scope:** Read-only adversarial audit. No code modified, no workflow dispatched,
no sandbox/PAT/secrets touched. Existing builder suites re-run: **exit 0**.

## Executive verdict: **CONDITIONAL PASS** (merge disabled code) / **FAIL** (enable as-is)

The design's skeleton is sound — no checkout, no referenced secrets, fail-closed
gates, server-side artifact validation, writable-surface enforcement. But as written,
**malicious build code can defeat the network isolation and forge build results**:
same-uid processes can `sudo` (nullifying iptables), reach the runner's
`ACTIONS_RUNTIME_TOKEN`, and egress over unfiltered IPv6. All are fixable inside the
GitHub Actions model (§6) — none requires abandoning it. **9C-5B must not enable
live dispatch until remediations R1–R4 land and are re-audited by test.**
Until then, `MockExecutor` remains the only active executor — the correct posture.

---

## 1. Trust boundaries & threat model

```
TRUSTED: ASSET API process (holds PAT, app secret, DB creds) ──dispatch──▶ GitHub API
UNTRUSTED: generated source + installed deps + build-time code (agent/user controlled)
MIDDLE:   GitHub runner VM (ephemeral) — executes untrusted code; holds only
          runner-scoped ephemeral credentials (runtime token, bundle URL)
Boundary crossings: (a) bundle tar + signed URL API→runner, (b) artifact zip runner→API,
(c) result.json runner→API (untrusted claims, validated structurally only)
```

Attacker capabilities assumed (per brief): full control of generated files and of any
code that runs during install/build (dependency lifecycle is `--ignore-scripts`, but
Vite build executes dependency/plugin code from the registry by design), same-uid
process access on the runner, knowledge of its own job's bundle URL.

## 2. Findings

### F1 — HIGH · Runner-user sudo voids egress enforcement
- **Evidence:** build/smoke steps run as the default `runner` user
  (`builder-build.yml:61-85`); GitHub-hosted runners grant that user passwordless
  sudo. Any code executed by the build (dependency/plugin code) can run
  `sudo iptables -F OUTPUT` and restore unrestricted egress. The workflow's
  iptables rules (`builder-build.yml:45-55, 69-73`) therefore bind only
  *accidental* egress, not adversarial code.
- **Exploitability:** trivial (`sudo` is passwordless on GH runners).
- **Impact:** registry allowlist and deny-all phases are unenforceable against
  malicious builds; combined with F2, exfiltration/forgery channels open.
  Direct ASSET impact remains bounded (no ASSET secrets/DB reachable from a runner),
  but the *stated* isolation guarantee fails.
- **Class:** FAIL (as written) → remediation R1 (§6).

### F2 — HIGH · `ACTIONS_RUNTIME_TOKEN` readable by same-uid build processes → result forgery
- **Evidence:** `actions/upload-artifact@v4` (`builder-build.yml:96`) authenticates
  via the runner-worker's runtime token, present in that process's environment.
  Same-uid build code can read `/proc/<worker-pid>/environ` and call the runtime
  artifact API directly, uploading a forged `build-output` artifact (fake
  `result.json` + `dist/`) racing or replacing the real one.
  Server `_collect` picks the first artifact named `build-output`
  (`github_executor.py:254-264`) and trusts `result.json` structurally
  (`:270-309`) — provenance is unverifiable from the API side.
- **Exploitability:** moderate (needs /proc inspection + runtime API call format).
- **Impact:** integrity of the build result for *that job only* (own project) —
  a forged "successful" version with attacker-chosen dist content. Cross-job
  impact: none (runtime token is run-scoped). Still violates false-success
  prevention principles if the project owner is hostile/agent is prompt-injected.
- **Class:** FAIL (as written) → remediations R1 (uid separation makes the token
  unreadable: `/proc/<pid>/environ` of another uid is denied) + R5.

### F3 — HIGH · Bundle HMAC key falls back to PAT / app SECRET_KEY
- **Evidence:** `_secret()` (`github_executor.py:48-49`) returns
  `settings.github_builder_token or settings.secret_key`. In the intended live
  configuration the **PAT itself** becomes the bundle-token HMAC key; without a PAT,
  the **JWT secret** is used. Tokens are transmitted to GitHub (dispatch inputs,
  runner env) — same key material then protects two protocols, and compromise of
  either context weakens the other. Tokens are HMACs (key not directly leaked),
  hence HIGH-by-design rather than actively exploitable today.
- **Fix:** dedicated `studio_builder_bundle_secret` setting, fail closed if unset (R4).

### F4 — MEDIUM · IPv6 egress unfiltered
- **Evidence:** workflow installs only `iptables` (IPv4) rules
  (`builder-build.yml:47-55, 70-73`); no `ip6tables` anywhere in the repo workflow.
  GH runners have IPv6 connectivity; same-uid code can egress over v6 bypassing
  every v4 rule (compounds F1 but is independently fixable).
- **Fix:** mirror DROP/allow rules with `ip6tables` (R2). **Class: FAIL** for the
  egress claim, trivial fix.

### F5 — MEDIUM · Bundle URL exposure surface (inputs + job env)
- **Evidence:** URL is a `workflow_dispatch` input (`builder-build.yml:19-22`) →
  stored in run metadata, readable by anyone with Actions read access for the run's
  life + history; and `BUNDLE_URL` is **job-level env** (`:31-33`), inherited by
  build-step processes, so build code can read/reuse it during the 15-min TTL
  (`github_executor.py:41,209-212`). Scope is job-bound and content is the owner's
  own sources — impact limited, but exposure is wider than intended ("never logged"
  holds for step logs; pipeline metadata is still an exposure).
- **Fix:** step-scoped env on the download step only; TTL ↓ to ~300s; pop-on-first-use
  server-side (R3).

### F6 — MEDIUM · Duplicate zip entries not rejected
- **Evidence:** validation checks size (25MB), count (≤500), `..`/absolute paths, and
  required entries (`github_executor.py:272-291`) but not duplicate names.
  `ZipFile.read("result.json")` resolves duplicates by internal dict order — an
  artifact with two `result.json` entries is ambiguous to downstream extractors.
- **Fix:** reject `len(names) != len(set(names))` (R5). **Class: FAIL** (trivial).

### F7 — MEDIUM · Build-step result integrity (fake dist / pre-written result)
- **Evidence:** build code runs before smoke/result writing and owns `dist/`;
  smoke checks are existence-only (`builder-build.yml:82-84`). Malicious build
  tooling can plant a fake `dist/index.html` that passes smoke even if the real
  build misbehaves. Mitigated partly by F2 remediation (uid separation prevents
  token theft, not dist forgery — dist *is* the build's job).
- **Honest bound:** the artifact is by definition untrusted output; it is served
  later only sandboxed (9A §5.4.2). Integrity here means "a build ran and produced
  these bytes," not "these bytes are benign." **Class: PARTIAL** — accepted with
  documentation; server must never treat artifact content as trusted code/data
  beyond static serving.

### F8 — LOW · Mutable action pin (`actions/upload-artifact@v4`)
- **Evidence:** `builder-build.yml:96`. Major-version tag can move upstream.
- **Fix:** pin full commit SHA (R6). No other third-party actions; no checkout (positive).

### F9 — LOW · Run matching by name substring (availability, not security)
- **Evidence:** `_await_run` (`github_executor.py:233-252`) polls newest 10
  workflow_dispatch runs and matches `job_id in run.name`. Queue bursts >10 runs
  could push the target out of the first page → timeout → fail-closed
  `builder_unavailable` (safe direction). Job ids are unguessable (`sj_`+20 hex).

### F10 — Positive verifications (PASS)
- `permissions: {}` (`builder-build.yml:24`) — the auto GITHUB_TOKEN is issued with
  **zero scopes**; workflow references **zero** `secrets.*` (grep-verified); no
  checkout ⇒ no persisted git credentials anywhere (this is the correct reading of
  "permissions prevents API access": it scopes the *job token*, while the separate
  runtime token is F2's concern).
- Bundle endpoint: verify-before-pop, expiry check, 404 indistinguishability
  (`routers/studio.py` download endpoint; `github_executor.py:57-82`).
- Server never extracts the artifact zip (reads two members only) ⇒ symlink/
  traversal extraction attacks have no server-side surface today; future preview
  extraction must re-audit (noted as constraint).
- Gates default-off verified by settings introspection (9C-3A) + factory tests.
- Dispatch duplicates: job idempotency + thread guard + claim CAS (9C-1/9C-3 tests).

## 3. Answers to the brief's audit questions (condensed)

1. **Credentials on runner:** `ACTIONS_RUNTIME_TOKEN/URL` (worker process env,
   same-uid readable — F2), job env `BUNDLE_URL`+`JOB_ID` (F5), runner-internal
   service sockets. `permissions:{}` zeroes the *GitHub* token's scopes but does
   not remove the runtime token. No ASSET secret is ever present. Steps receiving
   credentials: upload-artifact step (runtime token, after build); download step
   (bundle URL). Build step currently inherits job env (F5).
2. **Network isolation:** NOT enforceable as written — sudo (F1) + IPv6 (F4).
   Cleanup: trap flush per step + VM destruction; workflow timeout 10m bounds orphans.
3. **Bundle URL trace:** created in `execute()` (`github_executor.py:209-218`) →
   dispatch input (metadata-visible, F5) → job env (`builder-build.yml:32`) →
   curl argv via env expansion (not literal argv) → never echoed/logged by our code.
   Scope: job-bound HMAC, 900s TTL, multi-read (F5/R3).
4. **Artifact handling:** validated before trust (size/count/paths/required entries)
   except duplicates (F6) and provenance (F2/F7). No server-side extraction.
5. **Dispatch trust:** run-name matching sound (unguessable ids); duplicate dispatch
   prevented by job substrate; cancellation only via executor terminate (queued
   API-cancel exists for not-yet-started jobs); no checkout/secrets/write perms;
   one third-party action, major-pinned (F8).

## 4. Test evidence (existing suites, re-run this pass)
Builder suites (github+foundation+real): **exit 0** (28 tests). These cover the
fake-transport lifecycle, gates, token round-trip, artifact rejection paths, and
the workflow-posture assertions — they do **not** (and cannot) cover F1/F2/F4,
which are runtime properties of the hosted runner. Hence: source-level assertions
≠ runtime proof; F1/F2/F4 are classified on documented runner behaviour
(passwordless sudo for `runner`, same-uid `/proc` environ access, IPv6 availability)
and marked **PARTIAL→requires live re-test after remediation**, not VERIFIED-secure.

## 5. Required remediations before any live dispatch (9C-5B prerequisites)

| # | Remediation | Addresses |
|---|---|---|
| R1 | Dedicated unprivileged build user: trusted step creates `builder` user, chowns workspace, **revokes runner's sudo** (`chmod 000 /usr/bin/sudo` or remove from sudo group) before any untrusted step; install/build/smoke run as `builder` | F1, F2 |
| R2 | Mirror every iptables rule with `ip6tables` (install + deny phases) | F4 |
| R3 | Bundle URL as **step-scoped env** (download step only), TTL ≤300s, pop-on-first-use | F5 |
| R4 | Dedicated `studio_builder_bundle_secret` setting; remove PAT/SECRET_KEY fallback; fail closed if unset | F3 |
| R5 | Reject duplicate zip entries; (future) extract only via an allowlist extractor | F6, F7 bound |
| R6 | Pin `actions/upload-artifact` by full SHA | F8 |
| R7 | Regression tests: workflow-source assertions for R1–R3,R6 (restricted user, sudo revoke, ip6tables, step-scoped env); duplicate-entry rejection test; bundle-secret-required test | all |

## 6. Final decision

**Can a standard GitHub-hosted runner safely execute malicious generated code under
this implementation? No — not as written** (F1+F2+F4 void the isolation/integrity
claims against adversarial build code). **With R1–R6 it becomes defensible** for the
same reason CI systems generally accept this model: the blast radius is one ephemeral
VM holding no ASSET secrets, no DB route, and a 10-minute lifetime, with egress
enforced by the kernel for the unprivileged build user. That residual model
(ephemeral VM + uid separation + egress policy) is the standard one; the current
workflow simply doesn't enforce its own side of it yet.

**Verdict: CONDITIONAL PASS** — merging this code disabled is safe; **enabling it
(F1–F4 unremediated) would be a FAIL.** 9C-5B is safe to begin *as remediation +
live-verification work*, not as a PAT/dispatch exercise. Until R1–R4 land,
**MockExecutor remains the only active executor** — which is the correct posture today.

---

**Evidence:** full reads of `github_executor.py` (309 lines), `builder-build.yml`
(101 lines), bundle/artifact code in `github_executor.py:48-96,254-309`, router
download endpoint, `config.py:92-107` gates, `executor.py:104-140` factory;
builder suites re-run exit 0. No code modified; no workflow dispatched; no PAT
created or requested.
