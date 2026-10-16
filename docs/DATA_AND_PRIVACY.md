# Data & privacy (generic compliance baseline)

ASSET implements a **generic, regime-agnostic** baseline for data-subject
rights. It is intentionally not tailored to a specific regulation (GDPR / KVKK /
COPPA); refine it if/when a target jurisdiction is confirmed.

The three building blocks are: **export**, **erasure**, and a **retention
purge**, all backed by the append-only audit log (`docs/ADMIN.md`).

## Export

`GET /api/v1/users/me/export` (authenticated) returns a single JSON document
containing everything stored about the caller:

| Section | Contents |
| --- | --- |
| `profile` | id, name, email, role, level, goals, interests, created_at |
| `attempts` | every graded answer (module/question ids, skill, given answer, correctness) |
| `skill_mastery` | per-skill scores |
| `agent_memory` | the tutor's long-term notes about the learner |
| `chat_history` | all chat messages |
| `practice_questions` | on-the-fly quiz questions (incl. answers) |
| `enrolled_class_ids`, `taught_classes` | classroom membership / ownership |
| `authored_modules` | teacher content with questions |
| `agent_usage` | LLM steps and token counts |
| `audit_trail` | audit entries the user authored |

`export_schema_version` is included for forward compatibility. The export is
itself recorded as an audit event (`user.exported`).

In the UI this is the **Settings → Data & privacy → "Download my data"** button,
which saves `asset-export-user-<id>.json`.

## Erasure

`DELETE /api/v1/users/me` (authenticated, irreversible) removes the account:

- **Deleted**: chat history, attempts, skill mastery, agent memory, practice
  questions, enrollments, assignments the user created, classrooms they own
  (with their enrollments/assignments), and content modules they authored
  (with their questions). Attempts by *other* learners that pointed at those
  modules are preserved with the content reference nulled.
- **Anonymized (retained)**: `agent_runs.user_id → null` (cost accounting) and
  `audit_logs.actor_id → null` (audit trail integrity).
- **Audit**: a `user.erased` entry with `actor_id = null` and the numeric id is
  written, so the erasure is provable without retaining PII.

The response reports per-table counts under `erased`. After deletion the user's
existing access token stops working (`get_current_user` loads the row from the
database and returns `401`), and login fails.

The UI flow is **Settings → Data & privacy → "Delete my account"** (with an
inline confirmation).

## Retention

`app/services/retention.py` deletes the two unbounded tables once they age past
the configured window:

| Setting | Default | Table |
| --- | --- | --- |
| `RETENTION_CHAT_DAYS` | 365 | `chat_history` |
| `RETENTION_AGENT_RUN_DAYS` | 365 | `agent_runs` |

Run it from either surface:

```bash
# operator CLI (writes a cli.maintenance.purged audit entry)
cd apps/api
python -m app.cli purge --chat-days 180 --agent-run-days 180
```

```
# admin API (ad-hoc windows; audits with the admin as actor)
POST /api/v1/admin/maintenance/purge?chat_days=180&agent_run_days=180
```

Omit the query params / flags to use the configured defaults. Pass `0` to skip a
table.

## Notes

- Erasure ordering respects foreign keys, so it is safe under Postgres' enforced
  constraints as well as SQLite.
- Tokens are stateless JWTs; revocation relies on the user row no longer
  existing rather than a denylist. A dedicated revocation list is a possible
  future hardening step.
