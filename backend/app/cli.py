"""Trusted-operator CLI (USER_ROLES.md §1.3): `python -m app.cli grant-admin --email x --reason "..."`.

There is deliberately no public API for granting Admin.
"""

import argparse
import sys
from datetime import UTC, datetime

from sqlalchemy import select

from app.db.session import get_sessionmaker
from app.modules.audit.models import record_audit
from app.modules.users.models import PlatformAdmin, User


def _set_admin(email: str, reason: str, active: bool) -> int:
    with get_sessionmaker()() as db:
        users = list(db.scalars(select(User).where(User.email == email)))
        if len(users) != 1:
            print(f"Expected exactly one user with that email (found {len(users)}). The user must sign in first.")
            return 1
        user = users[0]
        grant = db.get(PlatformAdmin, user.id)
        before = {"status": grant.status} if grant else None
        if active:
            if grant is None:
                grant = PlatformAdmin(user_id=user.id, granted_at=datetime.now(UTC), status="ACTIVE")
                db.add(grant)
            grant.status, grant.granted_at = "ACTIVE", datetime.now(UTC)
        elif grant is not None:
            grant.status = "REVOKED"
        else:
            print("User is not an admin.")
            return 1
        record_audit(
            db,
            action="PLATFORM_ADMIN_GRANTED" if active else "PLATFORM_ADMIN_REVOKED",
            entity_type="platform_admin",
            entity_id=user.id,
            actor_user_id=None,
            actor_type="SYSTEM",
            before=before,
            after={"status": grant.status},
            reason=reason,
        )
        db.commit()
        print(f"{'Granted' if active else 'Revoked'} platform Admin for user {user.id}.")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("grant-admin", "revoke-admin"):
        p = sub.add_parser(name)
        p.add_argument("--email", required=True)
        p.add_argument("--reason", required=True)
    args = parser.parse_args(argv)
    return _set_admin(args.email, args.reason, active=args.command == "grant-admin")


if __name__ == "__main__":
    sys.exit(main())
