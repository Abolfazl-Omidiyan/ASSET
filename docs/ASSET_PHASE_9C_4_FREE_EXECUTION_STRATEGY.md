# ASSET — Phase 9C-4: Zero-Cost Builder Execution Strategy

**Date:** 2026-12-20 · **Author:** Principal Software Architect / DevOps Engineer
**Classification:** VERIFIED · PARTIAL · UNKNOWN · REQUIRES ACTION
**Scope:** Strategy and design only. Nothing was implemented, provisioned, pushed
for product use, or spent. No production/staging configuration was changed.
Inputs: 9A architecture, 9B-0 assessment, 9C-1 foundation (`976fe72`),
9C-2 experiments + 9C-2A addendum, 9C-3 implementation (`4971d38`+`10400ec` review fixes).

## Verdict

**Recommended zero-cost architecture: GitHub Actions ephemeral runners as the build
executor (behind the existing `BuildExecutor` protocol, mock still default) +
Cloudflare Pages direct-upload for separate-origin previews.** Both are genuinely
free within published limits (verified below), need no payment method, and reuse
patterns already proven in this repo (9C-2A E1 substitute ran a real isolated
install+build+smoke+egress-enforcement cycle for $0). Render Sandboxes remain the
documented upgrade path behind the same interface once budget exists — the 9C-3
adapter is already written and gate-disabled.

---

## 1. Verified free-tier limits (official sources, fetched 2026-12-20)

### GitHub Actions (this repo is private)
- Free plan includes **$12 USD/month of compute** (≈2,000 standard Linux 2-core minutes
  at $0.006/min) shared across *all* Actions usage in the account — **including the
  existing CI**. Artifact storage 500MB shared allowance; cache 10GB/repo.
- **Without a payment method on file, usage is simply blocked when the allowance is
  exhausted** — overage cannot silently bill (docs: "usage is blocked once you consume
  the included compute usage"). This makes a hard $0 ceiling enforceable by construction.
- Standard Linux runners: 4 vCPU-class ephemeral VMs, destroyed after the job;
  6h/job cap (our builds need ~1–3 min). Public repos run free unlimited — private
  repos (ASSET) draw from the $12 pool. *(VERIFIED: docs.github.com billing page.)*

### Cloudflare Pages (free plan)
- **500 builds/month**, 1 concurrent build, 20-min build timeout; 100 projects/account;
  20,000 files/site; 25 MiB max file; **deployments retained 30 days** (and 100 most
  recent always kept); 100 custom domains/project; preview deployments per commit/branch.
- Direct-upload deployments (pre-built `dist/` via API/Wrangler) do not consume git
  builds. *(VERIFIED: developers.cloudflare.com/pages/platform/limits.)*

### WebContainers (browser execution)
- **Commercial license required for production commercial use**; only prototypes/POCs
  are exempt. Pricing is sales-gated (enterprise offering). Additionally requires
  COOP/COEP headers and runs the build in the *teacher's browser* — wrong trust/time
  profile for a hosted product. *(VERIFIED: webcontainers.io/enterprise.)*
  → **Rejected for production use at any price tier we can assume $0.**

### Local execution on this machine (VERIFIED 9C-2A, unchanged)
- Docker: absent. Podman: absent. WSL2: distros present but **cannot start**
  (virtualization disabled in firmware). Native Windows processes offer no meaningful
  isolation from the API and egress control would need admin firewall changes.
  → No viable local executor today; enabling WSL2 (BIOS + feature + reboot) is an
  owner action that would only ever serve *development*, never hosting.

### Render (for contrast)
- Sandboxes: metered per active CPU/memory; creation currently refused without a
  payment method (9C-2 §1.1). Static sites are free (CDN + TLS + custom domains) —
  usable for preview hosting, with spin-down only affecting web services, not static.

## 2. Option comparison

| Option | Isolation | Network restriction | Persistence | Concurrency | Latency (dispatch→artifact) | Cost | Verdict |
|---|---|---|---|---|---|---|---|
| **GitHub Actions runner** (iptables-enforced egress, as proven 9C-2A) | Ephemeral VM per job, destroyed after; no ASSET secrets in job env by design | Registry allowlist via iptables OUTPUT rules (proven); deny-all offline rebuild proven | None needed — artifact returned via Actions API; sources stay in ASSET DB | Parallel jobs limited by minutes pool; queue via existing DB jobs | ~1–3 min (spin-up + install + build; measured step times 1–7s warm) | $0 within $12/mo pool (hard-blocked at limit without card) | **RECOMMENDED (build executor)** |
| Local Docker/Podman/WSL | Would be strong | Would be strong | n/a | n/a | n/a | $0 | **Unavailable today** (not installed / virtualization off) — dev-only if ever enabled |
| Browser WebContainers | In-browser WASM sandbox | Browser-mediated | Client-side only | Per-teacher device | Fast start, slow/shared CPU | **License required commercially** | **Rejected** (licensing + UX/trust profile) |
| Cloudflare Pages git builds | Build via CF (same commit→build model) | Build-time network per CF (not allowlist-controllable to our spec) | Deployments 30d retention | 1 concurrent (free) | ~1–5 min | $0 within 500 builds/mo | Viable **preview** host; as builder it needs source committed to a branch (noise + latency) — use direct upload instead |
| Render static site (free) | n/a (hosting only) | n/a | Per deploy | n/a | n/a | $0 | Viable preview fallback; Pages preferred (no spin-down behaviour to reason about) |
| Render Sandboxes (reference) | VM + provider allowlist | Provider-enforced | Ephemeral + snapshots | 100/group | Seconds | Metered; needs card | **Upgrade path** (9C-3 adapter ready, gate off) |

## 3. Recommended provider-neutral architecture (zero-cost instantiation)

```
ASSET API (trusted) ──durable job──▶ Executor.fire(BuildRequest)
                                        │
              ┌─────────────────────────┼──────────────────────────────┐
              │ default                 │ STUDIO_BUILDER_EXECUTOR=github-actions (staging only, later)
              ▼                         ▼
        MockExecutor            GitHubActionsExecutor (new, 9C-5)
        (deterministic,         1. bundle sources -> signed one-time download URL (ASSET API)
         CI contract)           2. workflow_dispatch (fine-grained token, server-side only)
                                3. runner: iptables allowlist (registry + DNS) -> npm ci
                                   --ignore-scripts -> build -> smoke -> upload-artifact
                                4. API polls run, downloads artifact, stores (ArtifactStore)
                                5. egress tightened to deny-all for build/smoke phases
                                        │
Preview: dist -> Cloudflare Pages direct upload (per-version deployment)
         -> https://<hash>.<project>.pages.dev served in sandboxed iframe
            (separate origin; owner access via unguessable URL + signed wrapper in 9C-5b;
             published versions use share-token paths)
```

Key properties:
- **Zero spend by construction:** Actions usage hard-stops at the $12 included pool
  (no payment method ⇒ no overage possible); Pages direct uploads don't consume the
  500-build budget and deployments auto-expire after 30 days (rebuild/re-upload from
  stored artifact anytime). Total new recurring cost: **$0**.
- **Budget guard (required):** builder dispatches share the $12 pool with CI. Cap
  builder dispatches per day in DB (e.g. `STUDIO_BUILDER_GITHUB_MAX_PER_DAY`, default
  conservative ~40 builds/day ≈ 120 pool-minutes) with the existing job-ceiling
  pattern; alert at 80% via logs. Measure actual pool consumption in staging week 1.
- **Token hygiene:** one fine-grained PAT (contents:read + actions:write on this repo;
  no other scopes), stored only as a Render env secret on staging/prod API services —
  never in repo, logs, or preview. Runner job env contains only a short-lived signed
  bundle URL (≤15 min, single use), no ASSET credentials, no DB route (runner egress
  iptables denies everything except registry/DNS during install, all during build).
- **Failure semantics inherit 9C-1/9C-3:** failed/timeout/cancelled runs map to
  `build_failed` / `builder_unavailable`; no version persisted — false-success
  prevention unchanged. Cancellation: GitHub run-cancel API called from the queued/
  running cancel path (closes the 9C-1 queued-only limitation for this executor).
- **Protocol swap-in later is free:** SandboxExecutor already implements the same
  interface behind its double gate; moving to paid sandboxes is an env change, not a
  rewrite.

## 4. Security analysis (delta vs 9A §6 / 9B-0 §9)

| Threat | Zero-cost design response |
|---|---|
| Malicious build scripts | Runner is ephemeral and secret-free; `--ignore-scripts`; deps allowlist (9C-1); iptables egress (install: registry only; build/smoke: deny-all) — proven pattern in 9C-2A |
| Token theft (PAT) | Server-side env only; fine-grained single-repo scope; rotation documented; runner never receives it (bundle via signed URL instead) |
| Preview origin attacks | Separate Pages origin, sandboxed iframe, CSP via `_headers`, `connect-src 'none'`; draft URLs unguessable + 30-day expiry (limitation below) |
| Cross-tenant leakage | Per-job bundle contains only that project's files; artifact download via one-time signed token; owner checks unchanged |
| Cost runaway | No payment method ⇒ provider hard-stops at free allotment; plus in-app daily dispatch cap |
| Supply chain | Template lockfile pinned; `npm ci` (not install) in runner; audit summary stored with build log (9C-3 follow-up) |

**Known limitation (accepted, documented):** free static hosting has no per-deployment
authentication — draft previews are protected by unguessable URLs + short retention,
equivalent to today's share-token model, weaker than signed owner-gated serving.
Signed-wrapper serving (API-proxied preview) is the 9C-5b hardening step if draft
privacy must be strict.

## 5. Staged implementation plan (no spend at any step)

| Step | Scope | Gate |
|---|---|---|
| 9C-5a | `GitHubActionsExecutor` + workflow file (bundle download, iptables phases, artifact upload) behind `STUDIO_BUILDER_EXECUTOR=github-actions`, default still `mock`; unit tests with mocked GitHub/HTTP clients (mirror 9C-3 sandbox tests) | Local tests green; no dispatch enabled anywhere |
| 9C-5b | Owner creates fine-grained PAT (one-time, ~5 min) → staging env only; enable executor on **staging**; live end-to-end: bundle → dispatch → artifact → version persisted | Staging-only; production untouched |
| 9C-5c | Cloudflare Pages direct-upload preview adapter + signed wrapper decision; Code-tab/iframe UI on a follow-up branch | Staging acceptance (generation→preview→revision→restore in browser) |
| 9C-6 | Running-job cancellation via GitHub cancel API; budget cap + usage logging; prod enablement decision (separate GO, mirrors 9B-5) | Explicit owner authorization |
| Later (paid, optional) | Flip `STUDIO_BUILDER_EXECUTOR=sandbox` once budget exists (adapter already implemented) | Separate authorization |

## 6. Verified vs assumed (explicit)

- **VERIFIED:** GitHub free-pool mechanics + hard stop without payment method;
  CF Pages free limits; WebContainers commercial-license requirement; local tooling
  absence (9C-2A); iptables-enforced allowlist/deny-all + offline build on a real
  ephemeral runner (9C-2A run 50620970605); 9C-1/9C-3 contracts and mock behaviour.
- **ASSUMED (must verify in 9C-5a/b):** Actions queue latency under our dispatch
  pattern; bundle-download-via-signed-URL ergonomics inside the runner; CF direct-upload
  API behaviour at our artifact sizes; PAT scope sufficiency for dispatch+artifact read.
- **UNKNOWN:** actual free-pool consumption rate of the existing CI (measure before
  setting the daily cap); whether the owner can create the PAT (account permissions).

---

**Evidence:** official docs fetched 2026-12-20 (GitHub billing, Cloudflare Pages limits,
WebContainers commercial terms, Render free/pricing/sandboxes from 9B-0); 9C-2A run
50620970605 logs; repo inspection (9C-1/9C-3 code on `feature/phase-9c3-real-builder`).
No infrastructure provisioned, no code changed, no push/deploy in this phase.
Stopped after reporting.
