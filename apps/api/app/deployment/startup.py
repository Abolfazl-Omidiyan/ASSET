"""Container startup migration selector.

Staging uses the identity-verified, same-connection runner. Every other
environment keeps the existing Alembic command.
"""

from __future__ import annotations

import os
import sys

from app.deployment.staging_guard import MigrationGuardError, run_staging_migrations


def main() -> int:
    if os.environ.get("ENVIRONMENT", "").strip().lower() == "staging":
        try:
            run_staging_migrations(os.environ)
        except MigrationGuardError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception:  # noqa: BLE001 - startup boundary must fail closed
            print(
                "ERROR: Staging migration execution failed.",
                file=sys.stderr,
            )
            return 1
        return 0

    from alembic.config import Config

    from alembic import command

    command.upgrade(Config("alembic.ini"), "head")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
