---
id: data/schema
titel: Postgres-schema med RLS och append-only journal
status: utkast
beroenden: [karna/rattelse, karna/perioder]
äger:
  - src/my_accountant/db/**
  - migrations/**
  - tests/db/**
kontext: [docs/adr/0003-postgres-rls-per-tenant.md, docs/arkitektur.md]
ensam: true
---

# Databasschemat

## Mål

Tabeller för tenants, räkenskapsår, verifikationer, rader, underlag, förslag,
godkännanden, outbox, ärenden (`minne/arenden`), mallar och instruktioner
(`minne/bokforingsmallar`), med `tenant_id` och RLS-policy på varje tabell.
Verifikationstabellen är append-only för applikationens roll.

## Checklista

- Vem: API:t och agentgraferna via kärnan.
- Lagregler: BFL 5 kap. 5 § (rättelse), 5 kap. 11 § (behandlingshistorik).
- Oåterkalleligt: migreringar i produktion.
- Kalendern (`mcp/kalender`): tabeller för avbockningar och egna aktiviteter.
- Test: Testcontainers med riktig Postgres. `UPDATE` och `DELETE` på verifikationer
  nekas för applikationsrollen.

## Öppna frågor

1. Supabase eller egen drift? A) egen Postgres i Sverige (rekommenderas för
   arkivkraven), B) Supabase i EU-region.
2. Verifikationsnummer: A) egen serie per tenant och år, speglad mot Fortnox
   (rekommenderas), B) bara Fortnox nummer.
