# 0003: Postgres med Row Level Security per tenant

Status: accepterad

## Sammanhang

Flera bolag i samma databas. En LLM får aldrig kunna läsa eller bokföra i fel bolag.
Rättelser ska ske med nya verifikationer (BFL 5 kap. 5 §).

## Beslut

- `tenant_id` på varje tabell och en RLS-policy på varje tabell.
- Applikationens databasroll saknar `BYPASSRLS`.
- Tenant sätts per transaktion från den autentiserade sessionen, aldrig från en
  parameter i ett verktygsanrop.
- Verifikationstabellen är append-only: rollen saknar `UPDATE` och `DELETE` på den.
  Rättelser är nya rader som pekar på originalet.
- Kärnan skriver verifikationen och en outbox-rad i samma transaktion.
- Migreringar med Alembic. Integrationstester mot riktig Postgres (Testcontainers).

## Konsekvenser

- pgTAP-test som misslyckas om en ny tabell saknar RLS-policy.
- Schemaändringar körs som ensamma noder i byggloopen.
