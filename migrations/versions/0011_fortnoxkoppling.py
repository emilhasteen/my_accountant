"""Which company at Fortnox each company is connected to, and the links that are being used.

No key or token is saved. The link itself is only in the saved answer of the call that made
it, as for every other change, and it stops working after 15 minutes.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from my_accountant.db.tables import tenant_table

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    tenant_table(
        "fortnox_links",
        sa.Column("state_hash", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "state_hash"),
        app="SELECT, INSERT, DELETE",
    )
    # At most one that is used and one that waits to be confirmed.
    tenant_table(
        "fortnox_connections",
        sa.Column("confirmed", sa.Boolean, nullable=False),
        sa.Column("fortnox_tenant_id", sa.BigInteger, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("organisation_number", sa.Text, nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("confirmed_by", sa.Text),
        sa.PrimaryKeyConstraint("tenant_id", "confirmed"),
        sa.CheckConstraint(
            "num_nonnulls(confirmed_at, confirmed_by) = CASE WHEN confirmed THEN 2 ELSE 0 END"
        ),
        app="SELECT, INSERT, UPDATE, DELETE",
    )
    # An index sees every company, whoever asks.
    op.create_index(
        "one_company_per_fortnox_company",
        "fortnox_connections",
        ["fortnox_tenant_id"],
        unique=True,
        postgresql_where=sa.text("confirmed"),
    )
