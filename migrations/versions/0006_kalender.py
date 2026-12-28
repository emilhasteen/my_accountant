"""What a company adds to its calendar. The days themselves are computed, never saved.

Nothing is changed or deleted: the last row about something is the one that applies.
"""

from __future__ import annotations

import sqlalchemy as sa

from my_accountant.db.tables import tenant_table

revision = "0006"
down_revision = "0005"

ADD = "SELECT, INSERT"


def _event_table(name: str, *items: sa.schema.SchemaItem) -> None:
    tenant_table(
        name,
        sa.Column("position", sa.BigInteger, sa.Identity(), nullable=False),
        *items,
        sa.Column("by", sa.Text, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "position"),
        app=ADD,
    )


def _occasion() -> tuple[sa.Column[str], sa.Column[str]]:
    """``kind`` and ``period`` of a ``CalendarActivity``."""
    return sa.Column("kind", sa.Text, nullable=False), sa.Column("period", sa.Text, nullable=False)


def upgrade() -> None:
    _event_table(
        "calendar_activities",
        sa.Column("activity_id", sa.Uuid, nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("ended", sa.Boolean, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("interval", sa.Text),
        sa.Column("first_due", sa.Date),
        sa.Column("last_due", sa.Date),
        sa.CheckConstraint(
            "num_nulls(name, interval, first_due) = CASE WHEN ended THEN 3 ELSE 0 END"
        ),
    )
    _event_table("calendar_marks", *_occasion(), sa.Column("done", sa.Boolean, nullable=False))
    _event_table(
        "calendar_own_days",
        *_occasion(),
        sa.Column("day", sa.Date),
        sa.Column("reason", sa.Text, nullable=False),
    )
    _event_table(
        "calendar_cases",
        *_occasion(),
        sa.Column("case_number", sa.Integer, nullable=False),
        sa.Column("linked", sa.Boolean, nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "case_number"], ["cases.tenant_id", "cases.number"]),
    )
