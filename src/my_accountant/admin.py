"""Add a company. Run by whoever runs the database, never through the API.

    python -m my_accountant.admin "Bolagets namn"

``DATABASE_URL`` is the owner of the tables and ``API_BASE_URL`` the public address.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from uuid import UUID, uuid4

from sqlalchemy import Engine, create_engine, text

from my_accountant.db.session import tenant_session


def add_company(engine: Engine, name: str) -> UUID:
    """Add a company without any users."""
    tenant_id = uuid4()
    with tenant_session(engine, tenant_id) as conn:
        conn.execute(
            text("INSERT INTO tenants (tenant_id, name) VALUES (:tenant_id, :name)"),
            {"tenant_id": tenant_id, "name": name},
        )
    return tenant_id


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lägg till ett bolag.")
    parser.add_argument("namn", help="bolagets namn")
    name = parser.parse_args(argv).namn.strip()
    if not name:
        parser.error("bolaget saknar namn")
    base_url = os.environ["API_BASE_URL"].strip().rstrip("/")
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        tenant_id = add_company(engine, name)
    finally:
        engine.dispose()
    print(f"Id: {tenant_id}")
    print(f"Adress i Claude: {base_url}/bolag/{tenant_id}/mcp")
    return 0


if __name__ == "__main__":
    sys.exit(main())
