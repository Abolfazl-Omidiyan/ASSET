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

2. **CLI** — for one-off changes against the configured database:

   ```bash
   cd apps/api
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
| `GET /admin/audit-logs?limit=&offset=` | Most recent audit entries, newest first. |

## UI

`/admin` is a client-side console (Overview · Users · Content · Audit log). It
guards itself: unauthenticated visitors are sent to `/login`, and authenticated
non-admins are redirected to `/dashboard`. The API is the real enforcement
point — the client guard is only for UX.

## Audit events

| Action | Written by |
| --- | --- |
| `admin.user.updated` | `PATCH /admin/users/{id}` (role/level change) |
| `admin.module.status_changed` | `PATCH /admin/modules/{id}/status` |
| `cli.user.promoted` / `cli.user.demoted` | `python -m app.cli` |
| `user.exported`, `user.erased` | Phase 7C data endpoints |

`detail` is a small JSON blob with action-specific context (e.g.
`{"role": "learner->teacher"}`).

## Notes / follow-ups

- The audit log is append-only by convention; there is no delete endpoint.
- Usage figures come from `agent_runs`; keep an eye on `tokens_today` as the
  primary cost signal.
