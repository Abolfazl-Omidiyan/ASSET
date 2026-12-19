# ASSET — Phase 9B-0: Builder Infrastructure Assessment

**Date:** 2026-12-19 · **Classification scheme:** VERIFIED · PARTIAL · UNKNOWN · REQUIRES EXPERIMENT
**Scope:** Read-only assessment and this document. Nothing was provisioned or modified: no
Render settings, DNS, databases, storage, deployments, Git pushes, migrations or code. No
`.env` or credential values were read. Strategy A (M0.1) was **not** executed — it requires
separate authorization.

**Inputs:** `docs/AI_STUDIO_BUILD_MODE_ARCHITECTURE.md` (9A), `docs/ASSET_PROJECT_ENGINEERING_HANDOVER.md` (M0),
`docs/ASSET_DEPLOYMENT_SAFETY_DECISION.md` (M0.1), live Render/GitHub APIs (read-only),
Render official docs (fetched 2026-12-19: `/docs/free`, `/docs/compute-plans.md`, `/docs/disks`,
`/docs/private-services`, `/pricing`).

---

## 1. Verified current-state inventory

### 1.1 Render workspace (VERIFIED via API, 2026-12-19)

| Resource | Facts |
|---|---|
| `ASSET` (production) | Web service, branch `feature/ai-studio-projects-foundation`, **autoDeploy=yes**, plan **free** (0.1 CPU / 512 MB, spins down after 15 min idle), Oregon, 1 instance, root `Dockerfile`, domains `assetaihub.ir` + `www.` verified |
| `asset-staging` | Web service, branch `master`, autoDeploy=no, plan **free**, Oregon, 1 instance |
| `asset-staging-db` | Render Postgres 16.16, free, **expires 2027-01-14** |
| Production DB | **Not on Render** — external (Neon per docs). Metadata/backup: UNKNOWN (§9) |
| Everything else | No disks, no object storage, no Redis/Key Value, no workers, no private services, no third service. No IaC (`render.yaml` absent) |

### 1.2 Render platform capabilities (VERIFIED from official docs)

| Capability | Evidence |
|---|---|
| Compute tiers | free 0.1 CPU/512 MB; Starter 0.5c/512 MB ($7/mo); Standard 1c/2 GB ($25/mo); Pro 2c/4 GB ($85/mo); up to 12c/96 GB. Same tiers for **background workers** |
| Free-tier spin-down | 15 min idle → ~1 min spin-up; 750 free instance-hours/workspace/month; no disks, no shell, no scale, SMTP ports blocked |
| Persistent disks | **Paid plans only**; $0.25/GB/mo; SSD, encrypted, 7-day snapshots; a service with a disk **cannot scale past one instance** and loses zero-downtime deploys |
| Background workers | Can **initiate** network requests but cannot receive any (no inbound, not even private). Ideal pull-model job consumers |
| Private services | Not publicly reachable; reachable only from same-region services on the private network |
| **Outbound (egress) control** | **No egress firewall/host-restriction product found in the official docs.** The security/private-services pages document inbound topology only; nothing documents restricting outbound hosts per service. This confirms Phase 9A risk R3 rather than assuming it: **REQUIRES EXPERIMENT** for enforcement options; today egress control is policy-by-construction only (allowlist + `--ignore-scripts` + lockfile) |
| Inbound IP allowlists | Available on web services (both existing services show `0.0.0.0/0` today) |
| Object storage | Render offers **none** (not on pricing page). Storage = disks or external S3/R2 |

### 1.3 Existing jobs/SSE infrastructure (VERIFIED in code — `studio_job_service.py`, `studio.py`)

| Capability | Status |
|---|---|
| Durable job rows, monotonic events, replay from any `seq` | VERIFIED |
| Worker claim + lease (900 s) + heartbeat (30 s), lease-expiry re-claim, `recover_jobs()` on boot, `_reconcile_before_execution` (no double-generation) | VERIFIED |
| SSE: keepalive pings, `stream_reconnect`, `Last-Event-ID` resume, client resume ×4 + `recoverFromJob`, idempotency keys, one-active-job constraint | VERIFIED |
| **Cancellation** | **UNRESOLVED** — no cancel endpoint or worker-cancel check exists; a job runs to completion/failure once started |
| Retry policy | PARTIAL — lease re-claim retries a crashed job (attempt_count), but there is no deliberate retry/backoff policy at the job level (provider-level backoff exists) |
| Worker model | In-process daemon threads inside the API container — **not usable for builds** (M0 §14.4: the trusted API must never execute generated code) |

Conclusion: the job/event/SSE substrate is reusable as-is for builder orchestration; the
*executor* must move out of the API process.

### 1.4 Agent Core readiness (VERIFIED — M0 §7)

The agent layer has no tools: no file read/write, no shell, no dependency install, no build,
no test execution; zero `subprocess`/`exec` in the API. Tool transport is undecided
(Phase 9A experiment E1: native OpenAI tool-calling vs JSON envelopes). Provider separation
is model-name-only on one shared key/endpoint.

---

## 2. Architecture comparison

### A. Entirely on Render

Builder = a Render **background worker** (or private service) running a Node image; API
dispatches signed jobs; builder pulls work, builds in ephemeral workspaces, uploads artifacts.

| Aspect | Assessment |
|---|---|
| Isolation | PARTIAL — separate service, separate image, **zero secrets in the builder** (achievable, enforced by us). But build process runs in the same container/namespace as the builder runtime: no kernel-level sandbox between generated `npm ci`/`tsc` and the builder process itself |
| Egress | VERIFIED UNRESOLVED — no Render egress firewall exists; a malicious dependency's install script could reach arbitrary hosts during build. Mitigations are policy-by-construction (`--ignore-scripts`, lockfile, allowlist) |
| Cost | Free tier: unusable (0.1 CPU, spin-down mid-build). Starter worker $7/mo is marginal for `npm ci`. Standard 1c/2 GB $25/mo is the realistic floor |
| Latency | Worker on free/starter has no spin-down (workers always on) — actually **better** than web services for build latency |
| Concurrency | 1 instance per worker service; a disk-backed service cannot scale beyond 1; queue depth bounded by build time |
| Storage/preview | No object storage; disks only on paid plans and force single-instance; preview hosting would need a second static web service or path on the builder (free web service spins down) |
| Ops | Lowest: same vendor, same CI patterns, same deploy model |
| Verdict | **Feasible for PoC/staging; inadequate enforcement for untrusted production builds** |

### B. Render control plane + external isolated build workers (RECOMMENDED)

Keep web/API/DB on Render; run the builder on infrastructure that provides real isolation
and egress control. Candidates: Fly.io (per-build VMs/microVMs, egress policies), Cloudflare
Workers/Containers, Google Cloud Run jobs (per-execution containers, no inbound by default),
or a small self-managed VM with Firecracker/gVisor + network policy.

| Aspect | Assessment |
|---|---|
| Isolation | Strong — per-job VM/microVM or gVisor sandbox; build cannot see builder runtime |
| Egress | Enforceable — VPC/firewall/allowlist per provider (e.g., Cloud Run VPC egress, Fly egress rules) — specifics REQUIRES EXPERIMENT per provider |
| Cost | Cloud Run: ~free at classroom scale (scale-to-zero, seconds-per-build CPU billing); Fly: ~$2–5/mo shared VM; both cheaper than a Render Standard worker |
| Latency | Cloud Run cold start ~seconds; acceptable vs 1-min Render web spin-down |
| Complexity | Highest of the three: cross-cloud auth (signed job tokens), artifact upload path, a second deploy pipeline |
| Verdict | **Best security-per-dollar once builds are untrusted; right target after PoC** |

### C. Dedicated isolated builder infrastructure

A small always-on VM (or k8s node) with Firecracker/gVisor, egress NetworkPolicy, object
storage, and a static preview server. Full control, full responsibility: patching, capacity,
monitoring. Over-provisioned for current scale (tens of builds/day); revisit if provider
limits bite or data-residency requires it.

### Comparison summary

| Criterion | A: all-Render | B: Render + external builder | C: dedicated |
|---|---|---|---|
| Build isolation | Medium (service boundary only) | High (per-job VM/sandbox) | High |
| Egress enforcement | None available | Yes (provider-dependent) | Yes |
| Secrets safety | VERIFIED achievable (builder with no DB/AI secrets) | Same | Same |
| Cost at current scale | $7–32/mo | ~$0–10/mo | $20–40/mo |
| Latency | Good (workers don't spin down) | Good | Best |
| Ops burden | Lowest | Medium | Highest |
| Time to first PoC | Fastest | Medium | Slowest |
| Suits untrusted prod builds | **No** | **Yes** | Yes |

---

## 3. Recommended architecture

**Phased: start with A, graduate to B. Rationale:**

1. **A unblocks the mechanics cheaply and immediately.** Phase 9A's PoC spike showed
   `npm ci` + `tsc` + `vite build` in ~3.5 s warm on modest hardware; the real unknowns
   (provider tool-calling reliability E1, multi-file generation success E3, install caching
   E5) are cheaper to answer on a $7 Render worker than anywhere else. The builder holds no
   secrets regardless of where it runs, so the PoC's blast radius is one ephemeral workspace.
2. **B is the production gate, and the assessment now has evidence for why.** Render
   verifiably offers no egress control (§1.2), and free/starter CPU makes npm installs slow.
   The moment builds execute model-authored dependencies at classroom scale, builds must run
   where egress can be enforced (B). The `artifact_key` + signed-job design from Phase 9A §5.4
   makes this a swap of the executor, not a redesign — the API contract (POST signed jobs,
   upload artifact, return report) is provider-neutral.
3. **C is deferred** with explicit triggers: sustained >20 concurrent builds, data-residency
   requirements, or a provider-egress gap.

Target end-state (B): API stays the only secret-holder and job orchestrator; external
builder pulls signed jobs (10-min HMAC expiry), builds in a fresh sandbox with registry-only
egress, uploads `dist` tarball to object storage (S3/R2), returns a structured build report;
preview is a separate origin serving signed-URL bundles; Render disks are not involved.

---

## 4. Security threat model (extends Phase 9A §6 with verified evidence)

| # | Threat | Status of mitigation today |
|---|---|---|
| T1 | Malicious build executes beside secrets | MITIGATED BY DESIGN — builder holds no DB/AI/user secrets; API gains no exec surface (VERIFIED zero `subprocess` in API today) |
| T2 | Preview JS attacks Studio origin (token theft) | Mitigation designed (9A §5.4.2): separate origin, iframe `sandbox` w/o `allow-same-origin`, CSP `connect-src 'none'`, signed 1-h URLs. NOT IMPLEMENTED. Current `next.config.ts` has no CSP at all (M0 S2) |
| T3 | **Build-time network egress (exfiltration, mining, SSRF)** | **VERIFIED UNRESOLVED on Render** — no egress-control product exists in Render docs. Policy-by-construction only (`npm ci --ignore-scripts`, pinned lockfile, dependency allowlist). Production gate = architecture B. REQUIRES EXPERIMENT: verify chosen B-provider's egress enforcement |
| T4 | Resource exhaustion (fork bombs, infinite loops, huge builds) | PARTIAL — design exists (time/CPU/mem caps, queue concurrency 2, per-user in-flight=1); nothing implemented; free-tier 0.1 CPU makes caps doubly necessary |
| T5 | Cross-tenant access to files/builds | Mitigated pattern exists (owner checks everywhere, VERIFIED); builder receives only the job's manifest; signed per-owner URLs designed, not implemented |
| T6 | Supply-chain poisoning via npm | PARTIAL — pinned template lockfile + allowlist designed; `npm audit` per build designed; registry compromise remains industry-residual |
| T7 | Prompt injection → harmful app content | PARTIAL — denylist moderation exists (weak, VERIFIED); classifier moderation deferred to 9F; preview-origin isolation bounds blast radius |
| T8 | Secrets leaking into generated apps | Low by design (agent context has no secrets; v1 apps get no secret channel); source scanning designed, not implemented |
| T9 | Preview URL sharing leaks private projects | Designed: 1-h owner-bound HMAC URLs; revocable share tokens. Not implemented |
| T10 (new) | Builder worker impersonation / job forgery | Requires signed job payloads with short expiry + TLS; designed (9A §5.4.1), must be implemented from day one of B |

---

## 5. Cost and capacity estimates (ESTIMATES — not verified by execution)

Build profile from the Phase 9A local spike: warm build ≈ 3.5 s wall on a laptop CPU; `npm ci`
dominates cold (≈19 s warm-cache). Assume pessimistically **30–90 s total per build** on a
1-CPU cloud instance including cold installs and upload. Classroom scale today: tens of
builds/day; concurrency need is low.

### Option A sizing (Render)

| Concurrent builds | Sizing | Monthly cost (ESTIMATE) | Notes |
|---|---|---|---|
| 1 | 1× Standard worker (1c/2 GB) | **$25** | queue ≤ a few minutes |
| 5 | 1× Standard + queue (concurrency 2–3 in-process) or 2× Standard | **$25–50** | single instance caps at ~2–3 parallel builds comfortably |
| 10 | 2–3× Standard workers (scale by instances; no disk attached) | **$50–75** | |
| 20 | 4× Standard, or 2× Pro (2c/4 GB) | **$100–170** | + artifact storage needs solving (no object storage on Render) |

Add $0.25/GB/mo if a disk is used for artifacts — but a disk forces single-instance, so it
conflicts with >1 concurrency; another reason A caps out.

### Option B sizing (ESTIMATE, Cloud Run jobs as reference)

| Concurrent builds | Sizing | Monthly cost (ESTIMATE) |
|---|---|---|
| 1 | scale-to-zero jobs, 1 vCPU/2 GB, ~60 s/build | ~$0–2 (plus object storage cents) |
| 5 | same, burst | ~$2–5 |
| 10 | burst + concurrency 5 | ~$5–12 |
| 20 | max-instances ~10 | ~$12–25 |

Plus object storage: ~70 KB gzip bundle + ≤2 MB sources per version; even 10k versions ≈
a few GB ≈ <$1/mo (S3/R2 ESTIMATE). Option C (dedicated VM with Firecracker): $20–40/mo
anywhere in 1–20 range, idle capacity wasted below ~10.

**Conclusion:** at every scale in range, B is equal or cheaper than A while being strictly
more secure; A's advantage is implementation speed, not cost.

---

## 6. Missing capabilities and dependencies

| # | Missing | Blocks | Dependency |
|---|---|---|---|
| 1 | Builder service/executor anywhere | All | Phase 9B |
| 2 | Agent file tools (`list/read/write/patch/set_dependencies/build/log`) | Create/edit flows | E1 tool-transport experiment |
| 3 | Golden Vite+React+TS template with pinned lockfile | Builds | — |
| 4 | Additive migration (`kind`, `studio_app_versions`, `studio_app_files`) | Persistence | M0.1 Strategy A first (safe deploy path) |
| 5 | Object storage account + `artifact_key` store/load | Version restore, previews | Provider choice (S3 vs R2) |
| 6 | Separate preview origin + TLS + sandbox/CSP + signed URLs | Safe preview | Domain control (owner); CSP headers (§4 T2) |
| 7 | Job **cancellation** endpoint + worker cancel-check (§1.3 gap) | UX + stuck-job recovery | Small API/worker change |
| 8 | Egress enforcement (T3) | Production builds | Architecture B + provider experiment |
| 9 | Provider separation (Studio vs Companion key/endpoint) | Cost/blast-radius isolation | Owner decision + config change |
| 10 | Production deployment safety (M0.1 Strategy A) + Neon backup confirmation | *Any* production deploy of builder work | Owner authorization |
| 11 | Staging DB expiry decision (2027-01-14) | Staging acceptance of builder work | Owner decision |

## 7. Implementation sequence (extends Phase 9A §9 / M0 §21.3; nothing starts without its gate)

1. **Gate:** M0.1 Strategy A executed (owner authorization) — deployment safety first.
2. **9B experiments (no prod impact, local/staging only):** E1 tool transport, E2 cold/warm
   build timing on candidate executors (Render Standard worker vs Cloud Run job), E5 install
   caching (npm ci vs cached store). These decide A-vs-B timing with data instead of estimates.
3. **9B:** template + additive migration + builder skeleton (A) behind
   `STUDIO_BUILDER_ENABLED=false` by default; signed jobs; artifact store abstraction against
   local disk, S3-ready.
4. **9C:** agent create-flow; read-only Code tab; sandboxed iframe preview with CSP.
5. **9D:** conversational edits; cancellation (§6.7); repair-loop hardening.
6. **9E:** versions/restore; publish-for-apps; object storage in production path.
7. **Graduation to B:** swap executor to external isolated builder when builds become
   production traffic — triggered by E2/E3 results, before 9F.
8. **9F:** hardening — egress enforcement (B), classifier moderation, cold-start tuning.

## 8. GO / NO-GO decision

**GO for Phase 9B (builder skeleton + experiments), under the same conditions as the M0.1
GO, plus:**

1. M0.1 Strategy A remains a hard prerequisite for anything deployed beyond local/staging;
   it has **not** been executed and requires separate owner authorization.
2. The builder must hold **zero secrets** from its first line of code (enforced in code
   review and by its Docker image).
3. Builds stay policy-by-construction only (`--ignore-scripts`, lockfile, allowlist) until
   architecture B provides enforced egress — production-facing builder execution is **NO-GO**
   until then.
4. Preview-origin work (domain, CSP, sandbox) requires owner involvement on DNS; do not
   assume the `assetaihub.ir` zone allows a new subdomain — UNKNOWN until asked.

**NO-GO for:** provisioning any infrastructure now; any production deploy; executing
Strategy A as part of this phase; UI redesign or Builder implementation (this phase is
assessment only).

## 9. Unresolved questions and required experiments

| # | Question | Class | Experiment |
|---|---|---|---|
| Q1 | Can the chosen B-provider enforce registry-only egress for build containers? | REQUIRES EXPERIMENT | Deploy a canary build job on Cloud Run/Fly; attempt non-registry egress; verify block |
| Q2 | Real cold/warm build time on 0.5–1 vCPU cloud instances | REQUIRES EXPERIMENT | E2: 10 cold/warm builds each on Render Standard and one B candidate |
| Q3 | npm install strategy: `npm ci` per job vs shared cache volume | REQUIRES EXPERIMENT | E5: time both (note: Render disks force single-instance; cache volume favors B providers) |
| Q4 | Provider tool-calling reliability (native tools vs JSON envelopes) | REQUIRES EXPERIMENT | E1: 20 tool-call turns across create/edit/repair |
| Q5 | Multi-file generation success rate + token cost across 8 families | REQUIRES EXPERIMENT | E3: 2 prompts/family through agent v0 |
| Q6 | Production DB (Neon): plan, backups, PITR, connection limits | UNKNOWN | Owner reads Neon dashboard metadata (no credentials shared with me); document in a follow-up |
| Q7 | DNS control for a separate preview subdomain (`preview.assetaihub.ir` or a second domain) | UNKNOWN | Owner confirms DNS provider access and wildcard TLS feasibility |
| Q8 | Render free instance-hours math with a fourth service (750 h/mo/workspace cap shared) | PARTIAL | Calculate at provisioning time; trivially fine for one small always-on worker ($7 plan is unaffected by hour caps, but free services share the pool) |
| Q9 | Iframe sandbox + `postMessage` error bridge across browsers | REQUIRES EXPERIMENT | E4 per Phase 9A |
| Q10 | Staging-DB fate (upgrade vs rebuild) before 2027-01-14 | REQUIRES ACTION | Owner decision |

## 10. Evidence index

- Render API (read-only, 2026-12-19): services, deploys, custom-domains, postgres, owners,
  projects — as recorded in M0 §11 and re-verified in M0.1 §1.
- Render docs (fetched 2026-12-19): `/docs/free` (spin-down, 750 h, no disks on free),
  `/docs/compute-plans.md` (CPU/RAM tiers), `/docs/disks` (paid-only, single-instance limit,
  no zero-downtime), `/docs/private-services` (inbound topology only; **no egress control
  documented**), `/pricing` ($7/$25/$85 tiers, $0.25/GB disk).
- Code: `studio_job_service.py` (leases/heartbeat/recovery/replay; no cancellation),
  `studio.py` (SSE/resume), zero-exec grep, `next.config.ts` (no CSP).
- Phase 9A §11 spike: 3.5 s warm build, 69 KB gzip bundle.
- M0/M0.1: CI evidence (524724f API failure; 5076fd8 green), topology, risks.
