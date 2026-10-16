"""Small operational CLI.

Usage (from ``apps/api``):

    python -m app.cli promote user@example.com
    python -m app.cli demote  user@example.com

Granting admin is intentionally not possible through the HTTP API.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.user import User
from app.services import audit


def _set_role(email: str, role: str, action: str) -> int:
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == email.lower().strip()))
        if user is None:
            print(f"No user found with email {email!r}", file=sys.stderr)
            return 1
        user.role = role
        audit.record(
            db,
            actor_id=None,
            action=action,
            target_type="user",
            target_id=user.id,
            detail={"role": role},
            commit=False,
        )
        db.commit()
        print(f"{user.email} -> {role}")
        return 0
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="ASSET admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    promote = sub.add_parser("promote", help="Grant admin to a user")
    promote.add_argument("email")
    demote = sub.add_parser("demote", help="Remove admin from a user")
    demote.add_argument("email")

    args = parser.parse_args(argv)
    if args.command == "promote":
        return _set_role(args.email, "admin", "cli.user.promoted")
    if args.command == "demote":
        return _set_role(args.email, "teacher", "cli.user.demoted")
    parser.error("unknown command")


if __name__ == "__main__":
    raise SystemExit(main())
