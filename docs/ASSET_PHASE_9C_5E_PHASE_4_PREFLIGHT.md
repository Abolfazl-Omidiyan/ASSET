# ASSET — Phase 9C-5E Phase 4 Preflight (no dispatch performed)

**Date:** 2026-12-22 · **Deployed code under test:** master `7f36c786…`
(staging `dep-dcko9ktbedkc73fu5uc0`) · **Budget: $0**
**Status: PREFLIGHT COMPLETE — STOPPED. No job dispatched, no env changed,
nothing merged/deployed. Awaiting explicit authorization for the live jobs.**

## 1. Staging executor configuration (authorized non-secret check) ✔

Method: Render API `GET /services/{id}/env-vars` (the `/envs` path 404s;
wrappers unwrapped internally). Only whitelisted non-secret values were
printed; secret-bearing keys are reported as presence booleans. **No secret
value was read into output, printed, or exposed.**

| Key (staging) | Result |
|---|---|
| `STUDIO_BUILDER_EXECUTOR` | `github-actions` |
| `STUDIO_BUILDER_GITHUB_ENABLED` | `true` |
| `STUDIO_BUILDER_PUBLIC_BASE_URL` | `https://asset-staging.onrender.com` |
| `GITHUB_BUILDER_TOKEN` | present: **true** (value never printed) |
| `STUDIO_BUILDER_BUNDLE_SECRET` | present: **true** (value never printed) |
| `STUDIO_BUILDER_SANDBOX_ENABLED` / `STUDIO_BUILDER_AGENT` / `STUDIO_BUILDER_ENABLED` | not set → code defaults (sandbox `False`, agent `stub`, builder enabled) |

This is exactly the previously approved owner-only conditional-pilot
configuration from 9C-5C/9C-5D §6 — unchanged by Phases 1–3 (no env writes
were made; Phase 3 only triggered a deploy).

## 2. Defaults and isolation ✔

- **MockExecutor remains the application default:** settings introspection
  on the reviewed tree — `executor='mock'`, `sandbox_enabled=False`,
  `github_enabled=False`, `agent='stub'`, `builder_enabled=True`.
- **Staging:** live at **`7f36c786b487…`** (merge of PR #16), `autoDeploy=no`.
- **Production:** live at **`b868f2fd04e2…`**, `autoDeploy=no`, and the
  env-vars check shows **zero builder-related keys** (no executor, token,
  bundle secret, or public URL) — production cannot dispatch builders and
  contains no builder code.
- **Owner-only pilot restrictions:** executor enabled only on staging under
  the flags above; no new users/access were enabled by Phases 1–3; budgets
  and limits are the 9C-5D §6 set (per-job concurrency, 900s server / 20m
  workflow timeouts, artifact caps, immediate-disable conditions).

## 3. Builder workflow run inventory (no unexpected runs) ✔

`builder-build.yml` total runs: **14**. Newest three:

| Run | Job | Conclusion | Head | Created |
|---|---|---|---|---|
| 50879305709 | sj_3d2f26b2… (9C-5C revision) | success | eac7eaf | 2026-12-21T19:20:46Z |
| 50879045761 | sj_434f2557… (9C-5C generation) | success | eac7eaf | 2026-12-21T19:19:24Z |
| 50877546327 | sj_494fb642… (9C-5C iteration) | failure | acb6638 | 2026-12-21T19:11:26Z |

**No builder run exists at `7f36c78` and none since the 9C-5C final pair** —
Phases 1–3 dispatched nothing. This inventory is the baseline for Test B's
"no runner allocated" evidence (run count/IDs before vs after).

## 4. Proposed validation cases and expected outcomes

### Test A — Benign build (live, 1 dispatch)
- **Method:** disposable staging account + app project (9C-5C harness pattern),
  one generation prompt using only template dependencies.
- **Expected:** job `succeeded`; workflow run at head `7f36c78` completed/
  success; install step runs `npm ci --ignore-scripts` (visible in run log);
  artifact `result.json` all-true adversarial checks (server rejects otherwise);
  version 1 persisted; preview ref issued. This is the first live proof of the
  pinned-lockfile install path.

### Test B — Adversarial dependency attempt (rejection before dispatch)
- **Expected outcome definition:** job fails with classified `invalid_files`;
  **no new `builder-build.yml` run** appears (count stays 14 / newest ID
  unchanged); no version persisted; therefore no runner exists to generate
  any DNS query from the rejected dependency. Failure recorded in job events.
- **⚠ Design flag found in preflight (decision needed at authorization):**
  staging runs the **stub agent** (no `STUDIO_BUILDER_AGENT` env → `stub`),
  which never edits `package.json`, and the public API has **no file-upload
  path** for app projects (the files route is GET-only,
  `studio.py:302-316`). A prompt-only submission therefore cannot
  deterministically produce the evil `package.json` fixture live. Options:
  - **A (recommended):** owner authorizes a *temporary* staging env toggle
    `STUDIO_BUILDER_AGENT=llm` for the Test B window only (reverted + redeploy
    immediately after), with a prompt engineered to add an unapproved
    dependency + attacker URL. LLM compliance is probable but not guaranteed;
    if it never emits the tampered file the result is *inconclusive*, not a
    policy pass. Policy gates (agent tool → service → executor choke point)
    make a real dispatch of the tampered set the failure mode we are testing
    for — bounded to a disposable project, registry-IP-only TCP as backstop.
  - **B (fallback/complement):** deterministic fixture executed locally
    against the exact deployed tree `7f36c78` (fake transport, zero-dispatch
    assertion — already the unit-test shape), plus the live run-inventory
    correlation from §3. Weaker "live" claim; zero env risk.
  - Combined A+B gives both live and deterministic evidence; owner to choose
    scope at authorization. **No env change is made under this preflight.**

## 5. Preflight verdict

**READY for Phase 4 authorization**, with the Test B mechanism decision (§4)
explicitly reserved to the owner. All eight preflight items verified:
config flags ✔ · secret presence without exposure ✔ · mock default ✔ ·
staging `7f36c786` ✔ · production `b868f2f` ✔ · owner-only restrictions ✔ ·
no unexpected runs ✔ · cases + expected outcomes defined ✔.

---

**STOP — awaiting explicit authorization for the live validation jobs**
(including the Test B option A/B decision). Nothing dispatched, deployed,
merged, or reconfigured in this preflight; $0 spent.
