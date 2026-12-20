# ASSET — Phase 9B-0: Builder Infrastructure Assessment

**Date:** 2026-12-20 (supersedes the 2026-12-19 version at `216ccb3`, retained in Git
history; material changes: Render **Sandboxes** discovered in official docs, Strategy A
executed, PR #6 merged, staging at `da08fbe`, production promotion halted at 9B-3 C5)
**Classification:** VERIFIED · PARTIAL · UNKNOWN · REQUIRES EXPERIMENT
**Scope:** Assessment and this document only. Nothing was provisioned or modified: no
Render settings, DNS, databases, storage, deployments, pushes, merges, migrations, or
code. No `.env` or credential values read. Evidence: Render + GitHub APIs (read-only),
official Render docs fetched 2026-12-20 (`/docs/free`, `/docs/compute-plans.md`,
`/docs/disks.md`, `/docs/sandboxes.md`, `/pricing.md`), repo inspection, Phase 9A spike
measurements (local, §11 of 9A doc), Phase 9B-3 staging evidence.

---

## 1. Verified current-state inventory

### 1.1 Render workspace (VERIFIED via API, 2026-12-20)

| Resource | ID | Facts |
|---|---|---|
| `ASSET` (production) | `srv-dbag948m7kps738o7vfg` | Web service, branch **`master`**, **`autoDeploy=no`**, plan **free** (0.1 CPU / 512 MB), live `524724f4329e` (`dep-dcj1cg3l550s73bcpoo0`) |
| `asset-staging` | `srv-dcgq4sq9lscs73dkvnm0` | Web service, branch **`master`**, **`autoDeploy=no`**, plan **free**, live `da08fbe0372d` (`dep-dcjfjgc0916s73aku8gg`) |
| `asset-staging-db` | `dpg-dcgq2qom7kps739itk60` | Render Postgres, plan **free**, status available, **expires 2027-01-14T20:22:03Z** |
| Production DB | — | **Not on Render.** External (docs say "Neon, Supabase or equivalent" — vendor not pinned). Metadata/backup: §2 |
| Everything else | — | No disks, no object storage, no Key Value, no workers/private services, no sandboxes yet, no third service, no IaC (`render.yaml` absent) |

Platform facts for existing services (VERIFIED, official docs):
- Free web services: spin down after 15 min idle, ~1 min spin-up, ephemeral filesystem
  (lost on redeploy/restart/spin-down), 750 free instance-hours/workspace/month,
  single instance only, no disks/shell/scaling, cannot receive private-network traffic.
  Observed live this phase: staging root request timed out at 30s during a cold start.
- Free Postgres: 1 GB, **expires 30 days after creation** (+14-day grace, then deletion),
  **no backups, no managed pooling** on free tier.
- One Docker image per service (Next standalone + FastAPI grafted, UID 1000) — see
  `Dockerfile`, `docker/space/start.sh`. CI (`.github/workflows/ci.yml`): API pytest on
  Postgres 16 + Alembic `upgrade head`/`check`; web lint/typecheck/vitest/Playwright/build;
  three Docker builds. Latest relevant runs: PR #6 `50521065262` ✓, master `50542371410` ✓.

### 1.2 Response-header posture (VERIFIED by live fetch)

- `https://assetaihub.ir/` → 200 with **CSP, X-Frame-Options, X-Content-Type-Options all ABSENT**.
- Staging root timed out (cold start) in this pass — treat identically to prod per code
  (`next.config.ts` has no `headers()`; M0 S2).
- Implication: the main app itself needs a headers decision independent of the builder;
  the *preview* origin (§5) must ship its own strict CSP regardless.

### 1.3 Existing jobs/SSE substrate (VERIFIED in code)

Reusable as-is for builder orchestration: durable `StudioJob` rows, idempotent create
(project-row lock), one-active-job constraint, monotonic `(job_id, seq)` events,
claim+lease (900s)+heartbeat (30s), lease-expiry re-claim, `recover_jobs()` on boot,
`_reconcile_before_execution` (no double-execution after crash), SSE keepalive +
`stream_reconnect` + `Last-Event-ID` resume, client resume ×4 then event replay,
all proven live in Phase 8H.

Gaps (VERIFIED):
- **Cancellation: absent.** Only a `CANCELLED` state constant exists — no cancel endpoint,
  no worker-side cancel check (grep: single hit at `studio_job_service.py:36`). A started
  job runs to completion/failure. Builder needs cancel (user stop, timeout kill) — new work.
- **Retries: PARTIAL.** Lease re-claim retries *crashed* jobs (`attempt_count`); there is
  no deliberate job-level retry/backoff policy (provider-level backoff exists in `llm.py`).
  Builder must add its own bounded policy (build retry ≠ re-claim).
- **Worker model:** in-process daemon threads inside the API container — correct for LLM
  jobs, **unusable for builds** (trusted process must never exec generated code; API has
  zero `subprocess`/`os.system`/`Popen` — re-grepped this pass).

### 1.4 Agent Core readiness (VERIFIED — M0 §7, re-grepped)

No tools exist: no file read/write, shell, install, build, or test execution anywhere in
`apps/api/app`. Provider transport = OpenAI-compatible `complete_json` with retries/failover;
native tool-calling support is model-dependent (**REQUIRES EXPERIMENT E1**, 9A §10).
Moderation is a local denylist (weak, known). Provider separation is model-name-only on one
shared key/endpoint (M0 §8 discrepancy stands).

---

## 2. Production database (external) — UNKNOWN

Production Postgres is **not** on Render. In-repo docs name only "Neon, Supabase or
equivalent" (`docs/DEPLOY_RENDER.md:10,52,143`). No access was used or sought; no
credential values were read. **UNKNOWN (owner to supply metadata only):** vendor exactly,
plan tier, storage/compute/connection limits, backup/PITR inclusion + retention, last
restore-test date. Consequences already recorded in M0.1 (§6): no migration-bearing
production deploy until answered + downgrade/restore rehearsed on staging; the pending
`da08fbe` promotion carries no migrations and is unaffected. Free-tier Render Postgres
facts above apply only to staging DB (which itself expires 2027-01-14 — decision open).

---

## 3. Can Render isolate builds and restrict egress? (the pivotal question)

Two distinct Render mechanisms, very different answers:

### 3.1 Ordinary services (web/private/background worker) — PARTIAL/NO
- Service boundary is real (separate container/process, own env), so a builder worker can
  hold **zero secrets** — achievable and enforceable by construction (VERIFIED pattern).
- **Egress control: NONE documented.** Official docs describe inbound topology (private
  networking same-region, inbound IP rules on paid tiers for datastores/services) and
  abuse mitigations (free-tier suspension for "uncommonly high" service-initiated traffic).
  No per-service outbound allowlist product was found in `/docs/free`, `/docs/compute-plans.md`,
  `/docs/disks.md`, or pricing pages. Conclusion: on a plain Render worker, egress
  restriction is **policy-by-construction only** (`--ignore-scripts`, template lockfile,
  dependency allowlist) — anything a malicious install script wants to reach, it can reach.
  This confirms 9A risk R3 with primary evidence. **Do not assume otherwise.**
- Background workers: initiate outbound, receive none (ideal pull-model consumers);
  plans identical to web (Starter 0.5c/512MB $7 → Standard 1c/2GB $25 → Pro 2c/4GB $85).
- Persistent disks: paid only, $0.25/GB/mo, single-instance only, kills zero-downtime
  deploys, inaccessible during build/pre-deploy/one-off jobs — wrong tool for build output.

### 3.2 Render Sandboxes (public beta) — VERIFIED from official docs, REQUIRES EXPERIMENT
`https://render.com/docs/sandboxes.md` (fetched 2026-12-20):
- **Isolated VMs for untrusted code** ("AI agents, code interpreters, builds, tests"),
  ephemeral filesystem (deleted on terminate), custom Docker images, file upload/download
  (whole directories), snapshots ($0.08/GB/mo) for reusable prepared state.
- **Network controls: "Control outbound traffic with allowlists"** + unique public HTTPS
  URLs per exposed port. This is the egress enforcement missing from §3.1 — documented,
  but must be proven in our spike (E2) before being relied on.
- Compute pay-per-use: 1c-2g $0.12/active-CPU-hour + $0.038/hr provisioned RAM; scaling to
  32c-128g. **Nothing charged while suspended.** Concurrency: 100/group (Hobby),
  5,000 (Pro), 10,000 (Scale); max session length unlimited; idle-suspend available.
- SDKs: Python (`render>=1.10.0`, sync+async) and TypeScript (`@renderinc/sdk>=1.9.0`) —
  the Python SDK fits the existing FastAPI codebase with no new service/language.
- **Beta caveats (VERIFIED):** public beta — "APIs, defaults, and limits might change";
  explicitly **no private networking** to other Render services/datastores yet (for the
  builder this is acceptable, even desirable: sandboxes must not reach the DB);
  per-group concurrency limits can be raised on request.

Verdict on the pivotal question: **Render can isolate builds safely only via Sandboxes**
(isolated VM + egress allowlist + no private-network path to datastores by design).
A plain worker service cannot provide egress enforcement and must not be the production
answer for untrusted builds.

---

## 4. Storage options for sources and build output

| Store | Fit | Evidence/notes |
|---|---|---|
| PostgreSQL TEXT/BYTEA (sources) | **Recommended for sources** (9A §5.6): content-addressed blobs deduped by sha256, manifests per version. Sizes are tiny (spike sources ~10KB; cap 2MB/project). Free staging PG is 1GB — ample for staging; prod Neon limits UNKNOWN (§2) once answered, size accordingly. | VERIFIED pattern (existing artifact_json practice) |
| Render persistent disk | Not recommended for artifacts: single-instance, no zero-downtime deploys, inaccessible at build time, $0.25/GB/mo | VERIFIED (disks docs) |
| Sandbox snapshots | Good for *cache* (preinstalled `node_modules` template snapshot → cuts install time), $0.08/GB/mo; not a serving store | VERIFIED (sandboxes docs/pricing) |
| External object storage (S3/R2-compatible) | **Recommended for built artifacts** (`dist.tar.gz` by content hash): ~70KB gzip/bundle (spike-measured), so even 100k versions ≈ 7GB ≈ low single-digit $/mo at typical ~$0.015/GB-mo (ESTIMATE — verify vendor pricing at adoption). Render offers none natively. | ESTIMATE pricing; mechanism VERIFIED unnecessary on Render |
| Render static sites (free, CDN+TLS) | Viable preview host for *published* bundles if per-version path routing fits; custom domains + managed TLS included. Per-project dynamic signed URLs still need an app-layer gate in front. | VERIFIED (free docs: static sites free, custom domains, managed TLS) |

## 5. Separate preview domain, TLS, sandboxing, CSP, expiring access

- **Origin separation (VERIFIED feasible):** Render provides custom domains with managed
  automatic TLS on web services and static sites (free docs + pricing: 2 domains included
  on Hobby, then $0.25/domain/mo). A dedicated preview hostname (e.g. `preview.<domain>`
  or a `*.onrender.com` static site for staging) puts generated JS on an origin that
  shares **no cookies/storage** with `assetaihub.ir` — this, not iframe attrs alone, is
  the tenant-isolation boundary (9A §5.4.2).
- **Iframe sandbox:** `sandbox="allow-scripts allow-modals"` (no `allow-same-origin`),
  `referrerpolicy="no-referrer"`. Main-app header absence (§1.2) does not transfer:
  preview responses must ship CSP (`default-src 'self'; connect-src 'none'; frame-ancestors <app origins>`),
  `X-Content-Type-Options` — set by the preview server, verified in the E2 spike by header inspection.
- **Expiring access:** app-level HMAC signed URLs (owner+project+version, ≤1h) for drafts;
  revocable `share_token` for published (mirrors today's publishing). TLS is Render-managed
  on the hostname; expiry is ours to enforce in the signing layer (build-time verification).
- **Runtime permission surface:** v1 generated apps get no mic/camera/geolocation grants
  (no `allow=` attributes), consistent with 9A §5.4.2; Google's `requestFramePermissions`
  analogue is a later, explicit decision.

---

## 6. Architecture comparison

### A. Entirely on Render
- **A1 — Background worker service** (plain container, pull model): cheapest to stand up,
  same CI/deploy patterns; **no egress enforcement** (§3.1) and no kernel/OS isolation
  between builder runtime and build scripts. Suitable only as a throwaway spike.
  Cost: Starter $7/mo (0.5c/512MB — `npm ci` will be slow/OOM-risky), Standard $25/mo
  (1c/2GB realistic floor), Pro $85/mo (2c/4GB).
- **A2 — Render Sandboxes** (recommended evolution of A): per-job isolated VM, custom
  image (template baked in), **documented outbound allowlists**, snapshots for install
  caching, Python SDK (no new service/language), pay-per-active-use (no idle cost),
  concurrency 100+/group. Beta churn risk is the main counterweight.
  Extra cost vs today: sandbox usage only (§8) + optionally workspace Pro $25/mo if
  concurrency/limits require (Hobby's 100/group already exceeds our 20-concurrent target).

### B. Render control plane + external isolated workers
- Control plane unchanged (Render web/API/DB, disposable jobs); builds on Cloud Run Jobs /
  Fly machines / similar per-execution VMs with provider egress policy.
- Strongest isolation/egress story available today without beta dependence; per-second
  billing suits bursty classroom load; but adds a second vendor, cross-cloud auth
  (signed job tokens), artifact-transfer path, second deploy pipeline. Cost at current
  scale is comparable to A2 (ESTIMATE, §8) — the premium buys maturity, not capacity.

### C. Dedicated isolated builder infrastructure
- Self-managed VM/host (Firecracker/gVisor, egress NetworkPolicy, object storage, static
  preview server). Full control; full operational burden (patching, capacity, monitoring)
  for tens of builds/day. Over-provisioned now; revisit only on data-residency or
  provider-limit triggers.

| Criterion | A1 worker | A2 sandboxes | B external | C dedicated |
|---|---|---|---|---|
| Build isolation | Service boundary | **VM + ephemeral fs** | VM/job | VM |
| Egress enforcement | **None** | **Allowlist (documented)** | Yes (provider) | Yes (ours) |
| Private access to ASSET data | None by construction (no creds) | None possible (no private net in beta) | None by construction | None by construction |
| Maturity risk | Low | **Beta/API churn** | Low–Med | Low |
| Idle cost | $7–25/mo always-on | **~$0 idle** | ~$0 idle | Fixed VM |
| Ops burden | Lowest | Low | Medium | Highest |

---

## 7. Recommended architecture (delta from 9A §5.4)

Adopt **A2 (Render Sandboxes) for the PoC and staging**, with **B held as the production
hardening path** decided at the E2 gate:

1. **Builder execution:** API-side orchestrator (existing job substrate) creates one sandbox
   per build/edit job from a versioned template snapshot (preinstalled deps → fast cold starts);
   uploads only the job's file ops; runs `npm ci --ignore-scripts` only when the manifest's
   lockfile changed, then `tsc -b && vite build` + smoke check; downloads `dist` tarball;
   terminates sandbox regardless of outcome. Network policy: registry-only egress during
   install, **no egress** during build/test steps (allowlist per phase — prove in E2).
2. **No builder service to operate** on Render: the Python SDK is called from the existing
   API process, but *execution* happens inside the sandbox VM — the trusted-process
   invariant (9A principle 3) holds: API holds no exec surface, sandbox holds no secrets,
   no DB route (beta has no private networking — verified feature, not a gap here).
3. **Artifacts** to object storage by content hash (§4); **sources** to Postgres blobs (9A §5.6);
   **preview** from a separate-origin static host with signed URLs + strict CSP (§5).
4. **Production gate:** if the E2 spike shows beta instability or allowlist enforcement
   gaps, promote B (external workers) before any production builder traffic; A2 remains
   valid for staging/PoC either way. Revisit at 9C exit, not before.

## 8. Cost & capacity estimates — **ESTIMATES** (assumptions stated)

Build-time model (from 9A spike, local warm-cache): `tsc+vite build` ≈ 4s; `npm ci` dominates
cold builds. Planning assumption: **90s sandbox-alive per cold build, 30s warm (snapshot)**,
avg CPU 0.6 during install-heavy phases. All figures ±2× until E2 measures on Render.

Sandbox 1c-2g pricing: CPU $0.12/active-CPU-hr + RAM $0.038/hr provisioned.
Per cold build ≈ 0.12×0.6×(90/3600) + 0.038×(90/3600) ≈ **$0.0026**; warm ≈ $0.001.

| Concurrent builds | A2 Sandboxes (1c-2g) | A1 Worker Standard 1c-2g $25/mo | B Cloud Run Jobs (ESTIMATE) |
|---|---|---|---|
| 1 | ~$0.003/build pay-per-use; latency ~90s cold | Queue of 1: ~90s at 1 CPU (npm thrash risk) | ~$0.003–0.01/build, ~60–120s |
| 5 | Parallel VMs; same per-build cost; latency unchanged | Shared 1 CPU: ~5–8 min for last to finish | Parallel; same per-build cost |
| 10 | Parallel (limit 100/group Hobby); unchanged latency | ~15 min tail — interactive UX fails | Parallel; unchanged |
| 20 | Parallel (limit 100/group Hobby); unchanged latency | Unusable interactively; needs 2c-4g $85 ×2 slots, still queued | Parallel; unchanged |

Monthly at classroom scale (ESTIMATE: 30 builds/day avg, sandbox A2): ~900 builds × ~$0.002
blended ≈ **$2/mo** + optional Pro workspace $25/mo if limits/features require.
Object storage at 70KB/version: negligible (<$1/mo until ~50k versions).
Worker-hosted A1 is cheaper only at trivial volume and fails the concurrency/egress
requirements above 1–2 concurrent builds.

## 9. Security threat model (builder-specific delta to 9A §6)

| # | Threat | Mitigation in recommended design | Class |
|---|---|---|---|
| T1 | Malicious build/install scripts | Sandbox VM isolation; `--ignore-scripts`; template-owned configs; deps allowlist + pinned lockfile regenerated only inside sandbox | VERIFIED design; enforcement = E2 |
| T2 | Egress abuse (exfiltration, mining, SSRF to metadata) | Sandbox outbound allowlist (registry-only in install phase; none in build phase — to be proven) | REQUIRES EXPERIMENT (docs claim allowlists; beta) |
| T3 | Cross-tenant file/artifact access | Owner checks on all endpoints (existing pattern); sandbox receives only its job's files; signed preview URLs; published shares revocable | VERIFIED pattern |
| T4 | Preview-origin attacks on Studio session | Separate origin; sandboxed iframe w/o `allow-same-origin`; CSP `connect-src 'none'`; no ASSET cookies on preview origin; postMessage origin-checked | VERIFIED design (9A §5.4.2) |
| T5 | Resource exhaustion / cost runs | Per-job timeouts (sandbox runtime timeout), group concurrency caps, per-user 1 active job (existing), workspace size caps (9A §5.3) | PARTIAL (caps to implement) |
| T6 | Supply-chain poisoning | Pinned template lockfile; allowlisted deps only; audit summary stored per build | PARTIAL |
| T7 | Prompt-injected harmful apps | Existing denylist moderation on input+sources; publish gate deferred to 9E (classifier TODO) | PARTIAL (known weakness) |
| T8 | Secrets in generated code | Agent context contains no platform secrets; source scan rejects token patterns at intake | PARTIAL |
| T9 | Beta API churn (Sandboxes) | Isolate SDK calls behind one adapter module; B-path fallback decision at E2 gate | REQUIRES EXPERIMENT |

## 10. Missing capabilities & dependencies

| Capability | Status |
|---|---|
| Job cancellation (stop button / timeout kill at API level) | **Missing** — constant only; must be built (API marks job, sandbox terminate called) |
| Job-level retry/backoff policy for builds | **Missing** — lease-reclaim only; builder adds bounded policy |
| Agent tools (read/write/patch/install/build/log) | **Missing** — design in 9A §5.7; tool transport = E1 |
| Golden template + lockfile + snapshot | **Missing** — spike proves mechanics; snapshot build is 9B work |
| Object storage for artifacts | **Missing** (vendor choice at 9B; keys abstracted from day one) |
| Preview origin + signed URLs + error bridge | **Missing** — design §5; main-app headers also absent today (§1.2) |
| App-version/file-blob schema | **Missing** — additive migration designed 9A §5.6; gated by Neon answers only for *production* |
| Staging DB survival past 2027-01-14 | **Blocked decision** (R4 in M0.1 doc) |
| Provider generation health (HTTP 400 since 9B-3) | **Blocked externally** — unrelated to infra choice; re-verify before 9C demos |

## 11. Implementation sequence (post-assessment; none started)

1. **E2 spike (staging, disposable):** Python SDK sandbox create → upload template snapshot →
   allowlist-egress `npm ci` → build → download dist → terminate; header/CSP check on a
   preview path; record cold/warm timings + per-build cost. Gate for everything below.
2. **E1 spike:** provider tool-calling vs JSON-envelope reliability (20-turn smoke).
3. **9B skeleton:** additive migration (staging first), template in repo, builder adapter
   (sandbox calls behind one module), build-only job type, artifact store (staging: filesystem
   volume/object bucket per §4 decision), Code tab read-only + iframe preview behind `kind=app`.
4. **9C agent create-flow** for the exact §7 PoC request; bounded repair loop; failure drills.
5. **9D edits** (`apply_patch`, cancel endpoint, retry policy), **9E** publish/restore/GC,
   **9F** hardening (classifier moderation, main-app CSP), **9G+** gated expansion (9A §9).

## 12. GO / NO-GO

**GO (conditional) for the E1/E2 spikes and the 9B skeleton on staging.** Rationale:
isolation+egress requirements are satisfiable on Render via Sandboxes (documented,
pay-per-use, no idle cost, no new service to operate); all other pieces reuse verified
substrate; no production surface is touched.

**Conditions:** (1) E2 must prove outbound allowlist enforcement + beta stability on a
disposable staging sandbox group before any user-triggered build; failure ⇒ fall back to
Option B decision before proceeding. (2) No production builder traffic until the A2-vs-B
gate is re-decided with spike data. (3) Staging-DB decision before 2027-01-14.
(4) Migration-bearing production deploys still gated on Neon answers (M0.1 §6).

**NO-GO for:** plain-worker builds in production (no egress control — §3.1);
in-process builds in the API under any option; treating sandbox beta limits as contractual.

## 13. Unresolved questions & experiments

| # | Question | Class | Resolution path |
|---|---|---|---|
| Q1 | Neon vendor/plan/backup/PITR/pooling (§2) | UNKNOWN | Owner metadata (10 min, Neon console) |
| Q2 | Sandbox outbound allowlist actually enforced? Phase-dephaseable (install-only egress)? | REQUIRES EXPERIMENT | E2 spike with egress probes |
| Q3 | Sandbox cold-start + snapshot-restore latency/cost on Render? | REQUIRES EXPERIMENT | E2 timings (replace §8 estimates) |
| Q4 | Beta API stability/limits for our workload (100/group Hobby; timeouts; SDK ergonomics in FastAPI workers) | REQUIRES EXPERIMENT | E2 + SDK adapter design |
| Q5 | Provider native tool-calling vs JSON envelopes | REQUIRES EXPERIMENT | E1 smoke suite |
| Q6 | Object-storage vendor + preview hostname/TLS provisioning | PARTIAL | Decide at 9B; Render static site vs external bucket behind preview host |
| Q7 | Provider HTTP 400 root cause (9B-3) — quota/model/config? | UNKNOWN (external) | Owner provider dashboard; re-run generation probe |

**Evidence index:** Render API (services: branch/autoDeploy/plan/live deploy for both;
Postgres list: free + expiry 2027-01-14T20:22:03Z — read-only, no env values);
official docs fetched 2026-12-20 (`/docs/free`, `/docs/compute-plans.md`, `/docs/disks.md`,
`/docs/sandboxes.md`, `/pricing.md` incl. sandbox/worker/Postgres pricing tables);
code greps (zero `subprocess` in API; no cancel function in job service); live header
fetch (prod: CSP/XFO/XCTO absent; staging: cold-start timeout); 9A spike measurements;
Phase 9B-3 staging evidence. No writes to any system; only this document changed.
