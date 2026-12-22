"""Who has a role in a company. Run by whoever runs the database, never through the API.

    python -m my_accountant.api.members add --tenant ID --subject ID --role ansvarig
    python -m my_accountant.api.members remove --tenant ID --subject ID

``DATABASE_URL`` is the owner of the tables and ``AUTH_ISSUER`` the login service.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError

from my_accountant.api.access import Role
from my_accountant.db.session import tenant_session


def add(conn: Connection, tenant_id: UUID, issuer: str, subject: str, role: Role) -> None:
    """Give a user a role, in place of any earlier one."""
    conn.execute(
        text(
            "INSERT INTO members (tenant_id, issuer, subject, role)"
            " VALUES (:tenant_id, :issuer, :subject, :role)"
            " ON CONFLICT (tenant_id, issuer, subject) DO UPDATE SET role = excluded.role"
        ),
        {"tenant_id": tenant_id, "issuer": issuer, "subject": subject, "role": role.value},
    )


def remove(conn: Connection, tenant_id: UUID, issuer: str, subject: str) -> bool:
    """Take a user's role away. ``False`` if there was none."""
    result = conn.execute(
        text(
            "DELETE FROM members WHERE tenant_id = :tenant_id"
            " AND issuer = :issuer AND subject = :subject"
        ),
        {"tenant_id": tenant_id, "issuer": issuer, "subject": subject},
    )
    return result.rowcount > 0


def main(argv: Sequence[str] | None = None) -> int:
    roles = {role.label: role for role in Role}
    parser = argparse.ArgumentParser(description="Lägg in och ta bort roller i ett bolag.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("add", "remove"):
        command = commands.add_parser(name)
        command.add_argument("--tenant", type=UUID, required=True, help="bolagets id")
        command.add_argument("--subject", required=True, help="id hos inloggningstjänsten")
        if name == "add":
            command.add_argument("--role", choices=roles, required=True)
    args = parser.parse_args(argv)

    issuer = os.environ["AUTH_ISSUER"].strip()
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        with tenant_session(engine, args.tenant) as conn:
            if args.command == "add":
                add(conn, args.tenant, issuer, args.subject, roles[args.role])
            elif not remove(conn, args.tenant, issuer, args.subject):
                print("användaren har ingen roll i bolaget", file=sys.stderr)
                return 1
    except IntegrityError:
        print(f"bolaget {args.tenant} finns inte", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print("klart")
    return 0


if __name__ == "__main__":
    sys.exit(main())
