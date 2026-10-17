# Admin tooling

ASSET has a single privileged role, `admin`. Admins can inspect platform
activity, manage users and moderate content. Everything an admin does is
recorded in an append-only **audit log**.

There is no way to become an admin through the public API — `POST /auth/signup`
accepts only `learner` / `teacher`.

## Granting admin

Two supported paths:

1. **Bootstrap allow-list** — set `ADMIN_EMAILS` (comma-separated) in
   `apps/api/.env`. Matching users are promoted on signup, and on login if they
   already exist (idempotent, so changing the list re-syncs access).

   ```
   ADMIN_EMAILS=owner@example.com,ops@example.com
   ```

2. **CLI** — for one-off changes against the configured database
   (run from the backend folder — the full path avoids the
   "cannot find the path" mistake):

   ```bash
   cd C:\ASSET\apps\api
   python -m app.cli promote user@example.com
   python -m app.cli demote  user@example.com   # returns them to "teacher"
   ```

CLI actions are also written to the audit log with `actor_id = null` (system).

## Endpoints

All routes are under `/api/v1/admin` and require a bearer token whose user has
the `admin` role (non-admins receive `403`, anonymous callers `401`).

| Method + path | Purpose |
| --- | --- |
| `GET /admin/stats` | Totals: users (by role), modules (by status), attempts, classes, agent runs and tokens today. |
| `GET /admin/users?role=&limit=&offset=` | Paginated user list. |
| `PATCH /admin/users/{id}` | Change a user's `role` and/or `level`. Admins cannot demote themselves. |
| `GET /admin/modules?status=` | All content modules with verifier output. |
| `PATCH /admin/modules/{id}/status` | Moderate a module (`draft` / `pending` / `published`). |
| `GET /admin/usage?days=14` | Agent-run counts and token usage per UTC day (LLM cost signal). |
| `GET /admin/usage/users?days=14` | **Per-user** rollup (Phase 15): AI tokens total + prompt/completion split, agent runs, chat messages, attempts and last active — every user, sorted by tokens. |
| `GET /admin/users/{id}/runs?limit=50` | **Run drilldown** (Phase 15): the exact agent steps one learner triggered (flow, step, agent, status, latency, tokens). Each peek is itself audited. |
| `GET /admin/audit-logs?limit=&offset=` | Most recent audit entries, newest first. |
| `POST /admin/maintenance/purge` | Delete rows older than the retention window (audited). |

## UI

`/admin` is a client-side console (Overview · Usage · Users · Content · Audit
log). It guards itself: unauthenticated visitors are sent to `/login`, and
authenticated non-admins are redirected to `/dashboard`. The API is the real
enforcement point — the client guard is only for UX.

| Tab | What you see |
| --- | --- |
| **Overview** | Stat cards (users, modules, attempts, agent runs today, tokens today) + a 14-day per-day token table. |
| **Usage** | Per-user AI token usage and activity for a selectable window (7/14/30/90 days), sorted by tokens. Click a row to expand the learner's recent agent steps. |
| **Users** | Name, email, level and role selector (promote/demote). |
| **Content** | Learning modules with author-verifier confidence; change publish status. |
| **Audit log** | Every privileged action, newest first — including who viewed whose run log. |

Teachers/admins additionally have the **`/improvements` console**: learner 👍/👎
feedback, the golden-eval trend, reflect-triggered policy versions, and
learner-signal improvement proposals.

## Accessing the admin panel (quick recipe)

```
1. Add your email to ADMIN_EMAILS in apps/api/.env (comma-separated)  …or-promote via:
   cd apps/api && python -m app.cli promote you@example.com
2. Log in at http://localhost:3000/login
3. The sidebar now shows Admin → opens http://localhost:3000/admin
```

Verification-only developer account in a fresh dev DB: `boss@example.com`
(`ADMIN_EMAILS` bootstrap) — password fallback `password123` in local dev.

## Research & case studies (Phase 15)

Admins can read the **complete record of what each person did with the agent**
and export it for case-study research — all audited:

| Surface | What it gives you |
| --- | --- |
| Admin → **Research** tab → *Conversation transcripts* | Pick a person and read their full dialogue with ASSET AI (learner + agent lines, message kinds, quiz groups, timestamps). API: `GET /admin/users/{id}/conversations`. |
| Admin → **Research** tab → *Case-study dataset* | One JSON covering **everyone**: conversations (292 rows in current dev data as of 2026-10-17), attempts, agent runs (flow/step/status/latency/tokens), feedback events, skill-mastery, modules. API: `GET /admin/research/export`. |
| Anonymized variant | `?anonymize=true` (or the second button) — participants become stable signup-order pseudonyms (`P001`, `P002`, … by user id) and names/emails/goals/interests are dropped. Use this for anything leaving the team. |
| Everything else | Usage tab (per-user token cost), run drilldown (`/admin/users/{id}/runs`), audit log. |

Two invariants the export guarantees:

1. **No credentials ever**: `password_hash` and tokens are not part of any
   export or screen regardless of mode.
2. **Every research read is logged**: `admin.research.exported` (with the
   anonymize flag and row counts) and `admin.user.conversations_viewed`.

> Publishing note: even pseudonymized learning data is personal data. For a
> paper or shared dataset, pair the anonymized export with consent from your
> participants (see `docs/DATA_AND_PRIVACY.md` for the participants' own
> export/erasure rights) and keep the identified file off shared storage.

## Tokens & passwords — what admins can never read

Two things are deliberately absent from the whole admin surface, by design:

- **Passwords.** Only bcrypt hashes are stored (`password_hash` in `users`).
  bcrypt is one-way — no admin, no DB dump, no API can show a password. The
  admin remedy is *reset*, never disclosure: there is no admin password-reset
  endpoint yet (roadmap), so for now the person simply logs in themselves; an
  admin may `python -m app.cli demote/promote` role or wipe the account and let
  them re-register. Any feature that "shows passwords" would be a security
  regression.
- **Raw login tokens.** The access JWT lives in the user's own browser
  (`localStorage` short-lived), and the refresh JWT is an `httpOnly` cookie —
  invisible to JavaScript and never sent in API bodies. Admins audit *session
  events* (logins, refreshes, signouts) through the audit log instead of
  peeking at credential material. Sharing a raw token would hand over the
  account; showing token *counts and costs* (below) is the correct analogue.

## What each learner's activity consists of

Per-user data ASSET keeps (and how the admin sees it):

| Data | Table | Admin view |
| --- | --- | --- |
| AI agent steps (tutor chat, planning, grading…) | `agent_runs` | Usage tab row + expandable run log (`/admin/users/{id}/runs`) |
| Chat messages they exchanged | `chat_history` | count in the Usage tab; user can export their own (Phase 7C) |
| Graded attempts (answers, correctness, skill) | `attempts` | count in the Usage tab; mastery/weak-skill mining lives on `/improvements` |
| Feedback (👍, per-skill improve notes) | `feedback_events` | `/improvements` summary + proposal history |
| Private memory (goals, goals/interests profile) | users / memory | visible to the learner only (their `/me`), not profiled in admin lists |
| Data exports / erasures | audit log | `user.exported` / `user.erased` entries |

## The database

Local dev uses SQLite at `apps/api/asset.db` (`DATABASE_URL`). Read-only peek
(the server can keep running; SQLite readers do not block the writer in
default mode):

```bash
python - <<'PY'
import sqlite3
con = sqlite3.connect('apps/api/asset.db')
print(list(con.execute("SELECT SUM(prompt_tokens+completion_tokens) FROM agent_runs")))
PY
```

Treat the file as production data even in dev: never copy it into shared
artifacts — it contains everyone's real activity snapshots.

## Handy checks

```bash
# total AI tokens (all users, all time)
#   Admin → Usage tab shows the per-user + windowed numbers directly.

# tokens per user over the last 30 days
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/v1/admin/usage/users?days=30"

# exact agent steps for one learner
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/v1/admin/users/12/runs?limit=50"

# who changed what, when
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/v1/admin/audit-logs?limit=100"
```

## Audit events

| Action | Written by |
| --- | --- |
| `admin.user.updated` | `PATCH /admin/users/{id}` (role/level change) |
| `admin.module.status_changed` | `PATCH /admin/modules/{id}/status` |
| `admin.user.runs_viewed` | `GET /admin/users/{id}/runs` — viewing one learner's agent log is itself a logged, sensitive access |
| `admin.user.conversations_viewed` | `GET /admin/users/{id}/conversations` — reading one person's full transcript |
| `admin.research.exported` | `GET /admin/research/export` — every dataset download (with anonymize flag + counts) |
| `admin.maintenance.purged` | `POST /admin/maintenance/purge` |
| `cli.user.promoted` / `cli.user.demoted` | `python -m app.cli` |
| `user.exported`, `user.erased` | Phase 7C data endpoints |

`detail` is a small JSON blob with action-specific context (e.g.
`{"role": "learner->teacher"}`).

## Notes / follow-ups

- The audit log is append-only by convention; there is no delete endpoint.
- Usage figures come from `agent_runs`; the Usage tab's per-user window is the
  default answer to "how much AI is each person using" — the daily table on
  Overview stays the platform-wide cost signal.
- Opening DB passwords/tokens to admins is intentionally out of scope (see
  "what admins can never read"). Policy changes would need a documented,
  reviewed security decision — not a feature request.
