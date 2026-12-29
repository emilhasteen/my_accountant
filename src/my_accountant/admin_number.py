"""Enter the organisation number of a company. Run by whoever runs the database.

    python -m my_accountant.admin_number ID ...

The ids are those of every company: the owner of the tables only sees one at a time. The
number of a sole trader is a personal number, so it is typed in the terminal without being
shown, and is never an argument, in a message or in a log. ``DATABASE_URL`` is the owner.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from getpass import getpass
from uuid import UUID

from sqlalchemy import Engine, create_engine, text

from my_accountant.db.session import tenant_session
from my_accountant.memory.profile import FieldChange, ProfileError, ProfileErrorCode, ProfileStore

_BY = "servern"


@dataclass(frozen=True, slots=True)
class _Company:
    tenant_id: UUID
    name: str
    has_facts: bool


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lägg in ett bolags organisationsnummer.")
    parser.add_argument("bolag", nargs="*", type=UUID, help="id för varje bolag")
    tenant_ids = parser.parse_args(argv).bolag
    if not sys.stdin.isatty():
        return _refuse("Kommandot behöver en terminal, så att numret inte syns eller sparas.")
    engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True)
    try:
        return _enter(engine, tenant_ids)
    except ProfileError as err:
        problem = str(err)
        if err.field:
            problem = f"numret {problem.removeprefix(f'{err.field}: ')}"
        return _refuse(f"{problem[0].upper()}{problem[1:]}.")
    finally:
        engine.dispose()


def _enter(engine: Engine, tenant_ids: Sequence[UUID]) -> int:
    companies = _without_number(engine, tenant_ids)
    if not companies:
        print("Inget bolag saknar organisationsnummer.")
        return 0
    print("Bolag utan organisationsnummer:")
    for position, company in enumerate(companies, 1):
        print(f"{position}. {company.name}")
    answer = input("Vilket bolag? ").strip()
    if answer not in {str(position) for position in range(1, len(companies) + 1)}:
        return _refuse("Det finns inget bolag med den siffran i listan.")
    company = companies[int(answer) - 1]
    if not company.has_facts:
        return _refuse(f"Lägg in de andra uppgifterna om {company.name} först, via Claude.")

    print("Numret kan inte ändras sedan. Det syns inte när du skriver.")
    number = getpass("Numret: ").strip()
    if getpass("Numret igen: ").strip() != number:
        return _refuse("Numren är olika.")
    with tenant_session(engine, company.tenant_id) as conn:
        store = ProfileStore(conn)
        # This checks the form of the number. An error below undoes the proposal.
        change = FieldChange("organisation_number", number)
        proposal = store.propose([change], "Numret lades in på servern", _BY)
        if not _has_right_check_digit(number):
            problem = "är fel: kontrollsiffran stämmer inte"
            raise ProfileError(ProfileErrorCode.INVALID_VALUE, problem, change.field)
        version = store.approve(proposal.id, _BY).version
    print(f"Numret är inlagt för {company.name}. Uppgifterna har nu version {version}.")
    return 0


def _without_number(engine: Engine, tenant_ids: Sequence[UUID]) -> list[_Company]:
    """In the order of their names."""
    found: list[_Company] = []
    for tenant_id in tenant_ids:
        with tenant_session(engine, tenant_id) as conn:
            query = text("SELECT name FROM tenants WHERE tenant_id = :id")
            name = conn.execute(query, {"id": tenant_id}).scalar_one()
            profile = ProfileStore(conn).current()
        if profile is None or profile.organisation_number is None:
            found.append(_Company(tenant_id, name, profile is not None))
    return sorted(found, key=lambda company: (company.name.casefold(), company.tenant_id))


def _has_right_check_digit(number: str) -> bool:
    """The Luhn check of the last ten digits, the same for companies and people."""
    digits = [int(digit) for digit in number if digit.isdigit()][-10:]
    doubled = (digit * (2 - position % 2) for position, digit in enumerate(digits))
    return sum(sum(divmod(value, 10)) for value in doubled) % 10 == 0


def _refuse(problem: str) -> int:
    print(f"{problem} Inget har sparats.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
