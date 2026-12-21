# ASSET — Phase 9C-5B: GitHub Actions Executor Security Remediation

**Date:** 2026-12-20 · **Branch:** `feature/phase-9c3-real-builder` (local, unpushed;
extends `29a77af` audit) · **Budget spent: $0** (no PAT exists; nothing dispatched)
**Classification:** PASS · FAIL · BLOCKED · UNKNOWN

## Verdict: **CONDITIONAL PASS** — remediations implemented and test-verified;
**live dispatch remains NO-GO** until the two runtime verifications in §4 pass on a
real runner. The executor stays disabled by default (`mock` everywhere).

All six audit findings (F1–F6) are remediated in code/workflow and covered by tests.
What is *not* claimed: runtime proof on an actual GitHub-hosted runner (no dispatch
was performed this phase, by instruction). The workflow's adversarial self-probes
execute on first live dispatch and their booleans are server-enforced (§3).

---

## 1. Remediation mapping F1–F6 → R1–R6 (exact locations)

### R1 — Unprivileged build user (`builder-build.yml`, install/build steps)
- Trusted steps create `builder` (`useradd -m`), `chown` the app tree to it;
  **all untrusted execution** (install, build, smoke source) runs via
  `sudo -u builder env -i HOME=/home/builder PATH=…` — scrubbed environment,
  no `ACTIONS_*`, no `BUNDLE_URL` (now step-scoped, see R3), not in any
  privileged group, no sudo rights of its own.
- Kernel-enforced consequences: cannot read the runner user's `/proc/*/environ`
  (different uid ⇒ ptrace revalidation denies), cannot flush iptables (no
  CAP_NET_ADMIN, no sudo), cannot write the trusted `output/` dir (runner-owned,
  `chmod 700`).
- **Honest limitation (not overstated):** a separate Linux user is *not* complete
  host isolation. Same shared kernel (kernel-exploit surface), same VM network
  namespace (mitigated only by the iptables rules of R2, which the *trusted* shell
  controls), and processes of the same uid as each other. The runner worker process
  itself (runner uid) remains unreachable to builder-owned processes' memory/env
  only insofar as uid separation + `/proc` permission checks hold — true on Linux
  by default (`hidepid` not required for environ of other uids). Documented residual:
  kernel CVEs, runner-agent vulnerabilities, and any future credential the trusted
  steps might place in builder-readable locations (none today).

### R2 — IPv4 + IPv6 egress enforcement (workflow install & build steps)
- Every phase applies mirrored `iptables` **and** `ip6tables` rules:
  loopback + conntrack-established + phase-specific allows only
  (install: DNS resolver + registry IPv4/IPv6 addresses on 443; build/smoke: nothing).
  Setup runs under `set -e`-style guards with `trap … EXIT` flushes; probe failures
  exit before installing/building (fail closed — no result.json ⇒ server build_failed).
- Pre-install probes as `builder`: registry must answer 200, `example.com` must fail —
  a mismatch aborts before any package code runs.
- Proxy variables: builder steps use `env -i` (no inherited proxies); raw sockets
  still traverse the same OUTPUT chains. DNS tunneling during install remains a
  documented residual (resolver-only allowed; build phase denies DNS entirely).

### R3 — Signed bundle URL exposure reduced
- Removed from job-level env; now **step-scoped env on the download step only**
  (`builder-build.yml` download step). Build/smoke processes never receive it.
- TTL 900s → **300s**; bundles are now **one-time-use** (`pop_bundle` consumes on
  first successful serve; replay → 404). Verify-before-pop preserved (bad tokens
  don't burn the bundle). Owner/job binding via HMAC over `job_id|exp` unchanged.
- Residual (stated plainly): the URL is a `workflow_dispatch` input, so GitHub
  necessarily stores it in run metadata readable by repo-Actions readers during
  the ≤5-minute window. It cannot be hidden from run metadata; impact is bounded
  to that job's own sources, already known to the job owner.

### R4 — Dedicated bundle-signing secret
- `settings.studio_builder_bundle_secret` (new; env-injected by owner at enablement).
  `_secret()` (github_executor.py:48) now returns **only** that setting and raises
  `builder_unavailable` when unset. The PAT and `SECRET_KEY` fallbacks are deleted.
- Tests prove: missing secret ⇒ registration fails closed with zero HTTP calls;
  tokens minted under secret A do not verify under secret B; neither the PAT value
  nor `SECRET_KEY` can substitute.

### R5 — Archive validation hardened (`_validate_and_build_outcome`)
- Duplicate entries rejected — exact duplicates **and** post-normalization collisions
  (`./dist/index.html` vs `dist/index.html`) via `posixpath.normpath` sets.
- Non-regular entries rejected via unix mode type bits (symlinks/FIFOs/devices);
  entries *without* type bits (common) treated as regular (found by failing tests).
- Size discipline: ≤25MB compressed (existing), ≤25MB per file uncompressed,
  ≤100MB total uncompressed (zip-bomb guard), ≤500 entries — all fail closed.
- Server still never extracts the zip (reads `result.json` member only, stores
  opaque bytes) — no extraction path exists to abuse.
- **Result-integrity binding:** `ok=true` is accepted only with all-true
  `adversarial_checks` (`sudo_denied`, `runtime_token_unavailable`,
  `metadata_blocked`, `egress_blocked`) written by the *trusted* shell from probe
  exit codes. Missing/false checks downgrade to `build_failed` on the server.

### R6 — Action pinning
- `actions/upload-artifact@v4` → `@ea165f8d65b6e75b540449e92b4886f43607fa02`
  (v4.6.2, verified via GitHub API 2026-12-20; upstream commit signed, `verified:true`).
  It is the only third-party action; no checkout action exists in the workflow.

## 2. Changed files

| File | Change |
|---|---|
| `.github/workflows/builder-build.yml` | Rewritten: builder user, v4+v6 iptables phases, step-scoped bundle env, adversarial probes, trusted result writing, pinned action |
| `app/services/builder/github_executor.py` | Dedicated-secret `_secret()`; TTL 300; one-time `pop_bundle`; duplicate/symlink/size validation; adversarial-checks requirement |
| `app/core/config.py` | `studio_builder_bundle_secret` setting |
| `app/services/builder/service.py` | Writable-surface enforcement kept (9C-5A); no behavior change |
| `tests/test_studio_builder_github.py` | Secret-required + cross-secret tests; one-time replay; duplicate/collision/symlink/oversize/forged-result archive tests; updated workflow-posture assertions (user, ip6tables, pin, env scope) |

## 3. Tests executed (VERIFIED)

- `test_studio_builder_github.py` + foundation + real suites: **exit 0** (28+ tests incl. 6 new)
- Regression subset incl. llm/studio suites: **169 collected, exit 0**
- Ruff: clean on all new/changed files
- Adversarial *runtime* probes (sudo denial, `/proc` environ unreadable, metadata/
  egress blocked as builder) are **implemented in the workflow** and assert-verified
  by source tests; they execute only on a future live dispatch — **not yet runtime-proven**.

## 4. Final security verdict & 9C-5C gate

**CONDITIONAL PASS.** Against the brief's acceptance criteria:
1. No credential available to generated code authorizes GitHub API/artifact/Pages/ASSET
   access — builder uid has no sudo, no readable runner env, bundle URL never enters
   its environment. **PASS by construction + source tests.**
2. Generated code cannot alter enforced network policy — rules are root-owned iptables
   (v4+v6); builder cannot flush/replace them (uid separation), probes verify per run.
3. Bundle secret is unobtainable from the runner (never transmitted; HMAC is one-way);
   download credential is single-use, ≤300s, job-bound.
4. Success is determined by the trusted workflow shell (exit codes + probes), and
   re-validated server-side — forged `result.json` without adversarial evidence is rejected.
5. Artifact validation remains server-side and fail-closed (expanded in R5).
6. Cross-user isolation unchanged (owner-scoped jobs/projects, tested in 9C-1/9C-3).
7. Existing suites green (§3).
8. F1–F6 each closed by R1–R6 with tests — **except runtime proof**, below.

**Explicit recommendation: do NOT dispatch live yet.** 9C-5C may begin as
implementation of the enablement path (PAT creation by owner, staging env wiring,
first live dispatch as a *test*), but the executor must stay disabled until that
first live run demonstrates the in-workflow adversarial probes passing on a real
runner. If workstation/WSL isolation were required instead, note honestly: on this
dev machine WSL2 cannot start (firmware virtualization off) — the GitHub runner
remains the only free execution venue, with the residual shared-kernel risk
documented in R1 rather than concealed.

**Unverified runtime assumptions (for the 9C-5C live run to confirm):**
useradd/sudo availability inside the build job, `env -i` + `sudo -u builder`
behaviour with npm cache under `/home/builder`, ip6tables presence on the runner
image, registry IPv6 resolution, and run-metadata visibility window in practice.

---

**Evidence:** branch `feature/phase-9c3-real-builder` commits (local, unpushed);
test runs quoted in §3 ($0 spent; no sandbox/workflow/PAT created or dispatched;
no secret read). Stopped after remediation + verification — no live execution claimed.
