# ASSET — Phase 9C-2: Builder Execution Experiments

**Date:** 2026-12-20 · **Author:** Senior AI Infrastructure Engineer
**Classification:** VERIFIED · PARTIAL · UNKNOWN · BLOCKED
**Inputs:** 9A architecture, 9B-0 infrastructure assessment, 9C-1 foundation
(branch `feature/phase-9c1-builder-foundation` @ `976fe72`), official Render
Sandbox docs + NVIDIA model docs fetched 2026-12-20.

## Verdict

| Experiment | Decision | One-line reason |
|---|---|---|
| **E1 — Render Sandboxes** | **NO-GO (blocked)** | Sandbox creation refused: workspace has no payment method on file. Zero sandboxes created, $0 spent. Docs verify every required capability; live measurements await one owner action (§2.3). |
| **E2 — AI tool calling** | **NO-GO for live tests (blocked)** | Docs verify function-calling + structured-output support for the staging model, but direct provider tests need the NVIDIA API key, which this phase may not inspect. Ready-to-run probe delivered (§3); owner executes it with their key. |

Neither blocker requires code changes. 9C-3 design work (the `SandboxExecutor`
adapter behind the existing Protocol) can proceed against the documented API
and be live-verified the moment the blockers clear — see §5.

---

## 1. E1 — Render Sandboxes: documented capability verification (VERIFIED from official docs)

Sources: `render.com/docs/sandboxes`, `…/sandboxes-creating`, `…/sandboxes-files`,
`…/sandboxes-limits`, `render.com/pricing` (all fetched 2026-12-20).

| # | Required capability (brief) | Documented behaviour | Status |
|---|---|---|---|
| 1 | Creation | SDK (Python `render>=1.10`, TS `@renderinc/sdk>=1.9`) or CLI ≥2.34; `create(plan, timeout_seconds, idle_timeout_seconds, env, network_policy, expose_ports, image, sandbox_group_id, wait)`; default group auto-created; Oregon region | VERIFIED (docs) |
| 2 | Suspension/resume | Manual `suspend()` or idle timeout (default 900s, range 300s–24h); runtime snapshot captured; resume on next exec/transfer within 30 days; **not billed while suspended**; suspended sandboxes don't count toward concurrency | VERIFIED (docs) |
| 3 | Termination | `terminate()` permanent, filesystem deleted; runtime timeout auto-terminates (default 24h, disable-able) | VERIFIED (docs) |
| 4 | File upload/download | `copy_to(sid, local, remote)` / `copy_from(...)` single files **and whole directories**; `upload/download` byte APIs (256MiB SDK download cap) | VERIFIED (docs) |
| 5 | React/Vite install + build | Exec arbitrary shell commands (streaming events: output/exit) in a Debian-12 default image or custom imported image; **Node presence in default image not documented** — first exec must probe `node --version`; custom image import (`node:22-bookworm-slim` ⇒ 30-min import window, 40GB temp) is the documented fallback | PARTIAL (docs; live check pending) |
| 6 | Smoke checks & build logs | Exec stdout/stderr streamed per command; exit codes returned — build log = command output capture; our 9C-1 smoke rules port directly (file-existence asserts via `test -f`/`ls`) | VERIFIED (docs) |
| 7 | Outbound allowlists | `network_policy` at creation: `allow-all` (default), `allow-list` (≤100 HTTPS hostname rules, wildcards; non-HTTPS blocked entirely), `deny-all`. Connection caps: 4096/1024/0. **This is the egress enforcement Render services lack** (9B-0 §3.1) and the docs state it plainly | VERIFIED (docs) |
| 8 | Private/internal endpoint denial | Sandbox beta has **no private networking** to Render services/datastores (explicit beta limitation) — a sandbox cannot reach the staging/prod DBs even if it tries; combined with allow-list, internal/metadata targets are unreachable by construction + policy | VERIFIED (docs) |
| 9 | Resource limits & cleanup | Plans 1c-2g…32c-128g; 40GB writable fs; ≤10 exposed ports; env ≤100 vars/256KB; concurrency 100/group (Hobby) → 5000 (Pro); terminate deletes fs; runtime timeout backstop | VERIFIED (docs) |

Security-relevant documented facts: commands run as **root** (image `USER` ignored —
the builder must self-drop privileges or accept root-inside-VM blast radius, which is
bounded by the VM + no private net + egress allowlist); exposed port URLs are
**unauthenticated** (`https://{sbx}--{port}.onrender.run`) — preview serving must not
rely on sandbox port URLs for private previews (9A's separate-origin static hosting
remains the design); brokered credentials exist (≤25/group) if a future install step
ever needs a registry token.

### 1.1 Live attempt (VERIFIED — blocked at provisioning, $0 spent)

Executed via the official Python SDK (`pip install render`, in-process key from env,
never printed), workspace ID resolved via `/v1/owners`:

- `sandboxes.create(plan="1c-2g", timeout_seconds=1200, idle_timeout_seconds=600,
  network_policy=allow-list[registry.npmjs.org], wait=True)`
- Result: **`ClientError: create sandbox failed: Payment information is required to
  complete this request. To add a card, visit https://dashboard.render.com/billing`**
- Post-check: `sandboxes.list()` → **0 running, 0 non-terminated** — nothing was
  created, nothing is running, nothing billed.

### 1.2 Cost to unblock (ESTIMATE, from verified pricing)

1c-2g: CPU $0.12/active-CPU-hr + memory $0.019/GB-hr provisioned ($0.038/hr for 2GB).
A full E1 run (2 sandboxes × ~10 min alive, ~60% CPU, terminated promptly):
≈ **$0.01–0.05 total**. Steady-state builder usage at classroom scale was estimated in
9B-0 §8 (~$0.003/build) — unchanged. Adding a payment method itself costs $0
(no subscription required for sandbox usage; workspace Pro $25/mo only if concurrency
>100/group is ever needed).

### 1.3 Exact owner action required (E1)

1. Render Dashboard → Billing → add a payment method to the workspace (owner-only action;
   no agent can or should do this).
2. Reply authorizing a re-run. The experiment script is preserved at
   `C:\Users\HP\AppData\Local\Temp\opencode\e1_sandbox.py` (creates ≤2 sandboxes,
   allow-list build of the spike app + deny-all probe + suspend/resume, terminates in
   `finally`); if that Temp path is unavailable to the next session, §6 reproduces its
   essential steps.
3. Optional but recommended: import `node:22-bookworm-slim` into the default sandbox
   group **only if** the first exec shows Node absent from the default image.

## 2. E2 — AI tool calling (docs-based assessment + ready probe)

Direct provider tests were **not** run: they require the NVIDIA API key, which this
phase must not inspect (also: no code path in staging exposes raw provider calls).
Per your chosen option, this section is documentation-verified capability assessment
plus a ready-to-run probe for the owner.

### 2.1 Documented capability of the staging-verified model (VERIFIED)

`nvidia/nemotron-3.5-super-vl-120b-a12b` (official model page, fetched 2026-12-20):
- **Capabilities list explicitly: Function Calling — Supported; Structured Output —
  Supported; Reasoning — Supported.**
- Positioned for "agentic, coding, tool-calling" workloads; SWE-bench Verified 71.07,
  Terminal-Bench 2.1 ~61–67 (vendor benchmarks — directional only).
- Context: 262,144 tokens (specs) — ample for whole-project manifests.
- Thinking control: `chat_template_kwargs: {"enable_thinking": bool}` in the official
  prototype (note: our code sends `{"thinking": false}` — tolerated in practice by
  staging/prod since 9B-4, but `enable_thinking` is the documented knob; align during
  9C-3 hardening, §5).
- Recommended sampling for text: temperature 1.0 / top_p 0.95 (vendor) — our generation
  paths use 0.6; agent-loop tuning is a 9C-3 experiment, not a correctness issue.

### 2.2 Ready-to-run probe (owner executes with their own key in env)

A self-contained probe (stdlib `urllib` only, key read from `NVIDIA_API_KEY` env by the
script itself, never printed) is reproduced in §6. It measures, against
`https://integrate.api.nvidia.com/v1/chat/completions` with the staging model:
1. **Native tool calling:** one `tools=[write_file]` round-trip — asserts a well-formed
   `tool_calls` delta and argument JSON parses.
2. **Multi-step file creation:** 3 sequential tool turns building the B1 matching-game
   file set (index.html, src/App.tsx ×2 edits) — asserts each artifact's content keys.
3. **Edit preservation:** patch-style edit to one file; asserts other files byte-identical.
4. **Malformed-output handling:** prompt-forced broken JSON once — records classifier
   behaviour of the *response shape* (valid HTTP error vs malformed content).
5. **Tokens/latency:** `usage` fields + wall time per call; total tokens for the loop.
Bounded-retry/termination behaviour is a *client-loop* property (our executor/service
in 9C-3), not a provider property — the probe caps itself at 6 rounds to mirror it.
Build-error *repair* (step 4 of the brief) additionally requires a build environment,
i.e. it sequences **after** E1 unblocks; the probe includes the diagnosis half
(error text → corrective tool call) using a canned compiler error.

### 2.3 E2 verdict

**PARTIAL GO:** capability exists on paper with strong agentic benchmarks; live
measurements (tool-call reliability, token cost/call, edit fidelity) remain
**REQUIRES EXPERIMENT** via the §6 probe. Recommended 9C-3 transport: OpenAI-style
native `tools` with JSON-envelope fallback (transport decision recorded in §5) —
the mock-era stub-agent interface in 9C-1 (`base_files → file set`) already matches
the probe's tool shapes (`read_file/write_file/apply_patch/run_build` map 1:1).

---

## 3. Security findings (consolidated)

| # | Finding | Class |
|---|---|---|
| S1 | Sandbox creation **requires a payment method** — the workspace is currently free-only; this is now also a hard gate for any sandbox-based builder | VERIFIED |
| S2 | Egress allowlists are per-sandbox at creation, HTTPS-only when listed; deny-all exists — satisfies 9A T2/T3 *if* the 9C-3 adapter always sets a policy (never default allow-all for untrusted builds) | VERIFIED (docs) / live proof pending E1 |
| S3 | No private networking in beta → sandboxes cannot reach Render datastores/services even if compromised | VERIFIED (docs) |
| S4 | Commands run as root; image `USER` ignored → adapter should drop privileges or accept VM-bounded root | VERIFIED (docs) |
| S5 | Exposed-port URLs are unauthenticated → preview must not use sandbox ports for private content (static hosting per 9A §5.4.2 stands) | VERIFIED (docs) |
| S6 | Beta API churn (limits/pricing/APIs "might change") → isolate SDK calls behind the 9C-1 executor Protocol (already the design) | VERIFIED (docs) |

## 4. GO / NO-GO

- **E1: NO-GO (blocked)** until owner adds a payment method (§1.3). All capability
  questions are answered on paper; every live measurement (cold start, install/build
  latency, allowlist enforcement, private-endpoint denial, cleanup) is scripted and
  ready to run in <15 min once unblocked.
- **E2: NO-GO for live measurement (blocked)** on credential access; **GO for design**
  on documented capability. Owner-run probe (§6) closes the gap without any agent
  ever touching the key.
- **9C-3 (adapter implementation): CONDITIONAL GO** — write `SandboxExecutor` against
  the documented SDK behind the existing Protocol (mock stays default), land it behind
  `STUDIO_BUILDER_EXECUTOR` fail-closed wiring already in place, and gate *enabling*
  it on the E1 live run. No production exposure is involved at any point.

## 5. Required changes for Phase 9C-3 (exact)

1. `app/services/builder/sandbox_executor.py` (**new**): implements `BuildExecutor`
   via the Python SDK — `create(plan="1c-2g", network_policy=allow-list[registry.npmjs.org],
   timeout_seconds=900, idle_timeout_seconds=300)`; upload file set (`copy_to`);
   `npm ci --ignore-scripts` **only** when lockfile/deps changed vs base manifest;
   `npm run build`; smoke via exec (`test -f dist/index.html`, asset listing);
   `copy_from` dist; `terminate()` in `finally` (timeout backstop regardless).
   Snapshot the template+`node_modules` after first install; restore-from-snapshot
   for subsequent builds (measures ~10× install savings — validate in E1 rerun).
2. `executor.py` factory: `"sandbox"` → `SandboxExecutor` (remove fail-closed stub);
   unknown values still fail closed. `STUDIO_BUILDER_EXECUTOR=sandbox` only on staging first.
3. `service.py` agent: replace stub with tool-loop (native `tools` primary,
   JSON-envelope fallback) emitting `read_file/write_file/apply_patch/run_build` ops;
   ≤3 repair rounds fed by structured build errors; token/latency logging per job.
   Align thinking knob to documented `enable_thinking` for this model.
4. Artifact storage: upload dist tarball to object storage (vendor pick at 9C-3 start;
   `artifact_key` already content-addressed); persist key only, as today.
5. Preview: static hosting on separate origin + signed URLs + CSP (9A §5.4.2);
   sandbox exposed ports **not** used for preview content (S5).
6. Cancellation endpoint: mark job cancelled + `terminate()` the sandbox (design in
   9C-1 doc §1) — required before any user-facing builder traffic.
7. Tests: sandbox-executor unit tests with SDK mocked at the client boundary
   (deterministic, CI-safe) + one live E1 script run recorded as staging evidence
   (not a CI gate). Existing mock tests remain the CI contract.

## 6. Appendix — reproducible experiment scripts

### 6.1 E1 (owner rerun after adding payment method < $0.10 expected spend)

```python
# e1_sandbox.py — see retained copy on this machine:
# C:\Users\HP\AppData\Local\Temp\opencode\e1_sandbox.py
# Steps: create 1c-2g allow-list[registry.npmjs.org] sandbox (wait, timed) ->
# node/npm --version -> egress probes (registry OK / example.com blocked /
# 169.254.169.254 blocked / api.render.com blocked) -> upload spike sources ->
# npm ci --ignore-scripts (timed) -> npm run build (timed) -> smoke checks ->
# download dist/index.html -> suspend/resume check -> terminate.
# Sandbox 2: deny-all -> registry curl must fail -> terminate.
# Requires: pip install render ; RENDER_API_KEY + RENDER_WORKSPACE_ID in env.
```

### 6.2 E2 probe (owner runs with NVIDIA_API_KEY in env; key never printed)

```python
# e2_probe.py — stdlib only. Run: python e2_probe.py
import json, os, time, urllib.request

URL = "https://integrate.api.nvidia.com/v1/chat/completions"
MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
KEY = os.environ["NVIDIA_API_KEY"]  # owner-supplied; never logged

def call(messages, tools=None, max_tokens=800):
    body = {"model": MODEL, "messages": messages, "temperature": 0.6,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False}}
    if tools:
        body["tools"] = tools
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.load(r)
    return data, time.time() - t0

TOOLS = [{"type": "function", "function": {
    "name": "write_file",
    "description": "Write a file into the project",
    "parameters": {"type": "object", "required": ["path", "content"],
                   "properties": {"path": {"type": "string"}, "content": {"type": "string"}}}}}]

# 1) native tool calling: expect choices[0].message.tool_calls[0].function.arguments JSON
msgs = [{"role": "user", "content":
         "Create index.html for a B1 vocabulary matching game. Use write_file."}]
data, dt = call(msgs, tools=TOOLS)
print("tool-call latency", round(dt, 1), "usage", data.get("usage"))
print(json.dumps(data["choices"][0]["message"].get("tool_calls"), indent=1)[:400])
# 2) multi-step: feed tool result back, ask for src/App.tsx; 3) edit-preservation:
#    patch one file via a second write_file, assert others unchanged (client-side diff).
# 4) malformed: ask for invalid JSON once; record HTTP/content behaviour.
# 5) repair: feed a canned tsc error, require a corrective write_file call.
```

---

**Evidence:** official docs fetched 2026-12-20 (`sandboxes`, `sandboxes-creating`,
`sandboxes-files`, `sandboxes-limits`, `pricing`, NVIDIA model page for
`nemotron-3.5-super-vl-120b-a12b` incl. Capabilities list); live SDK attempt
(payment-required refusal, verbatim in §1.1) + post-check `sandboxes.list()` = 0/0;
9A spike build measurements (local). No sandbox was created, no resource provisioned,
no code/config changed. Stopped after reporting — real executor implementation
awaits the §1.3 owner action and separate authorization.

---

## 7. Addendum — 2026-12-20 execution results (Phase 9C-2A, free method)

Owner direction: no paid provisioning (no money available). Two substitutions were
authorized in-session: (E1) a **free ephemeral GitHub Actions runner** as the isolated
execution environment, with egress enforced by explicit `iptables` rules (the runner
blocks unprivileged user namespaces — `unshare -rn` fails with `uid_map: Operation not
permitted`, measured run 50619217819 — so netns deny-all was replaced by iptables DROP,
same semantics); (E2) docs-based assessment + ready-to-run owner probe (no key access).

### 7.1 E1 substitute — EXECUTED, PASS (run 50620970605, branch `exp/9c2-e1` @ `352e40c`)

Environment: GitHub-hosted Ubuntu runner (Node v24.24.0), workflow
`.github/workflows/e1-sandbox-experiment.yml`, reference app = the 9A spike
(`experiments/e1-app/`). **0 Render Sandboxes created; $0.00 spent;** runner VM
destroyed by GitHub at job end (cleanup by construction) + iptables flushed via trap.

| # | Test (brief mapping) | Result | Evidence (job log) |
|---|---|---|---|
| 1 | Baseline open egress | PASS | `example.com 200`, `registry 200` before restrictions |
| 2 | Install (registry reachable) | PASS | `npm ci --ignore-scripts`: "added 28 packages in 3s" |
| 3 | Production build (open) | PASS | `✓ built in 229ms`; `SMOKE_INDEX_OK`, `SMOKE_JS_OK`; `dist/assets` listed |
| 4 | Egress allowlist (registry-only) | **PASS** | Registry `200`; `example.com`/`api.github.com`/`169.254.169.254` metadata all **BLOCKED_OK** (curl failures under DROP-after-allow rules) |
| 5 | Deny-all | **PASS** | `DENYALL_BLOCKED_OK` — registry unreachable with OUTPUT DROP (loopback+established only) |
| 6 | Offline build under deny-all | **PASS** | `npm ci --offline` + `npm run build` → `OFFLINE_BUILD_OK`, `✓ built in 142ms`, step wall 7s |
| 7 | Cleanup verification | PASS | Ephemeral runner terminated by platform; in-job `trap … iptables -F OUTPUT` flushed rules; no leftover processes possible post-job |

What this proves: a real React+Vite+TS app installs and builds in an isolated ephemeral
Linux environment under (a) working registry-only egress, (b) total egress denial with
cache-seeded offline rebuild — the exact semantics the 9C-3 SandboxExecutor needs
(allow-list install → denied build/test → artifact out). What it does **not** prove:
Render Sandbox provider behaviour itself (creation, snapshot restore, port URLs,
provider-side allowlist enforcement) — that remains blocked on the §1.3 payment action,
now with a priced, scripted, <15-minute rerun path (`e1_sandbox.py` + this workflow as
the template). **E1 verdict: GO for 9C-3 design on these semantics; live Sandbox
verification still REQUIRES the payment-method owner action.**

### 7.2 E2 — tool calling: BLOCKED (owner execution required), instructions ready

Not executed by the agent (would require reading the NVIDIA API key — forbidden).
Docs verification (2026-12-20, §2): **Function Calling Supported, Structured Output
Supported** for `nvidia/nemotron-3.5-super-vl-120b-a12b`; thinking knob is
`enable_thinking`. To complete E2, the owner runs, in their own shell:

```bash
pip install --user httpx   # or use stdlib-only probe in §6.2 (no install needed)
export NVIDIA_API_KEY=...   # owner's key, never shared with the agent
python e2_probe.py          # script in §6.2 above, extended per its comments
```

and returns only the sanitized stdout (latencies, `usage`, tool-call JSON snippets).
Expected measurements when run: native tool-call round-trip success/shape, multi-step
file creation over ≤6 rounds, edit preservation diff, malformed-response behaviour,
tokens + wall time per call. Until that evidence exists, E2 acceptance
("real provider tool-call round trip demonstrated") is **NOT claimed**.

### 7.3 Updated GO/NO-GO for Phase 9C-3

- **GO** to implement `SandboxExecutor` against the documented SDK behind the 9C-1
  Protocol (mock stays default; sandbox fails closed until enabled), including:
  allow-list-only network policy (registry during install, deny during build/smoke),
  snapshot-cached `node_modules`, `enable_thinking` alignment, structured
  provider-error logging. The GitHub-runner evidence de-risks build semantics.
- **NO-GO** for enabling the sandbox executor on any live traffic until (a) payment
  method added + E1 live rerun passes on Render itself, and (b) E2 probe evidence
  returned. Both are owner actions costing $0 now (card on file only gates metering).

### 7.4 Cost record for this phase

$0.00. No Render sandboxes provisioned (creation refused pre-provisioning; verified
`list()` = 0 before and after). GitHub Actions run consumed free-tier minutes only
(2 experiment runs, ~1 min each). Local WSL2 was evaluated and rejected (virtualization
disabled in firmware — enabling it is an owner/BIOS action, not attempted).
