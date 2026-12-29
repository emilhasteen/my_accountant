"""A new company with its first manager (ADR 0017).

The role ``app`` still cannot write to ``tenants`` or ``members``. It can only call the
function, which adds the company of the session if there is none, and never changes another.
"""

from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    # The policies hold for the owner of the tables too, so the session decides the company.
    op.execute("""
        CREATE FUNCTION create_company(name text, issuer text, subject text) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            tenant uuid := nullif(current_setting('app.tenant_id', true), '')::uuid;
        BEGIN
            INSERT INTO public.tenants (tenant_id, name) VALUES (tenant, create_company.name)
                ON CONFLICT DO NOTHING;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            INSERT INTO public.members (tenant_id, issuer, subject, role)
                VALUES (tenant, create_company.issuer, create_company.subject, 'MANAGER');
            RETURN true;
        END $$
    """)
    op.execute("REVOKE EXECUTE ON FUNCTION create_company(text, text, text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION create_company(text, text, text) TO app")
