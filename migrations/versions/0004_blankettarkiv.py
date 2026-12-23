"""The form archive (ADR 0011). Shared by all companies, and only ever added to.

The tables have no tenant and no row level security: the content is the same for
everyone. There is no downgrade, since the history exists nowhere else.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"

SCHEMA = "kompetens"


def _moment(name: str) -> sa.Column[object]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def _table(name: str, *items: sa.schema.SchemaItem) -> None:
    op.create_table(name, *items, schema=SCHEMA)
    op.execute(f"GRANT SELECT, INSERT ON {SCHEMA}.{name} TO app")


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA {SCHEMA}")
    op.execute(f"GRANT USAGE ON SCHEMA {SCHEMA} TO app")
    # What was proposed, and how much had happened to the name at that time.
    _table(
        "proposals",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("definition", JSONB, nullable=False),
        sa.Column("reasoning", sa.Text, nullable=False),
        sa.Column("errors", JSONB, nullable=False),
        sa.Column("seen_versions", sa.Integer, nullable=False),
        sa.Column("seen_withdrawals", sa.Integer, nullable=False),
        _moment("proposed_at"),
        sa.PrimaryKeyConstraint("id"),
    )
    _table(
        "versions",
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("definition", JSONB, nullable=False),
        sa.Column("reasoning", sa.Text, nullable=False),
        sa.Column("approved_by", sa.Text, nullable=False),
        _moment("approved_at"),
        sa.PrimaryKeyConstraint("kind", "name", "number"),
    )
    _table(
        "withdrawals",
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("approved_by", sa.Text, nullable=False),
        _moment("at"),
        sa.PrimaryKeyConstraint("kind", "name", "number"),
        sa.ForeignKeyConstraint(
            ["kind", "name", "number"],
            [f"{SCHEMA}.versions.{c}" for c in ("kind", "name", "number")],
        ),
    )
