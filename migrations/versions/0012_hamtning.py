"""What a fetch from Fortnox saves besides the vouchers: accounts, opening balances and
which vouchers have a source document attached.

The columns are filled in by the next fetch. Until then no year counts as fetched.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from my_accountant.db.tables import tenant_table

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.add_column("financial_years", sa.Column("complete_as_of", sa.DateTime(timezone=True)))
    op.add_column(
        "financial_years",
        sa.Column("has_opening_balances", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    _table(
        "accounts",
        sa.Column("account", sa.Integer, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        key=("account",),
    )
    _table(
        "opening_balances",
        sa.Column("account", sa.Integer, nullable=False),
        sa.Column("amount_ore", sa.BigInteger, nullable=False),
        key=("account",),
    )
    _table(
        "attached_vouchers",
        sa.Column("series", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        key=("series", "number"),
    )


def _table(name: str, *columns: sa.schema.SchemaItem, key: tuple[str, ...]) -> None:
    """Something about a year that every fetch replaces."""
    tenant_table(
        name,
        sa.Column("year_start", sa.Date, nullable=False),
        *columns,
        sa.PrimaryKeyConstraint("tenant_id", "year_start", *key),
        sa.ForeignKeyConstraint(
            ["tenant_id", "year_start"], ["financial_years.tenant_id", "financial_years.start_date"]
        ),
        app="SELECT",
        sync="SELECT, INSERT, DELETE",
    )
