"""Nothing is ever taken out of a case, not even by the owner of the database."""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION only_added_to() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% is only added to', TG_TABLE_NAME;
        END $$
    """)
    # The current state in ``cases`` follows from the events, so that can be updated.
    for table, statements in {
        "case_intakes": "UPDATE OR DELETE OR TRUNCATE",
        "case_events": "UPDATE OR DELETE OR TRUNCATE",
        "cases": "UPDATE OF tenant_id, number, intake_id OR DELETE OR TRUNCATE",
    }.items():
        op.execute(
            f"CREATE TRIGGER only_added_to BEFORE {statements} ON {table}"
            " FOR EACH STATEMENT EXECUTE FUNCTION only_added_to()"
        )
