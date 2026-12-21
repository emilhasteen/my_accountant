---
id: data/rls-tester
titel: pgTAP-tester för total tenant-isolering
status: utkast
beroenden: [data/schema]
äger:
  - tests/db_pgtap/**
kontext: [docs/adr/0003-postgres-rls-per-tenant.md]
ensam: false
---

# RLS-tester

## Mål

pgTAP visar att en session för tenant A får noll rader från tenant B i varje
tabell, och ett test fäller grinden om en ny tabell saknar RLS-policy.

## Checklista

- Vem: CI.
- Test: noden är testerna.

## Öppna frågor

1. Körs pgTAP i samma Testcontainers-instans som övriga databastester
   (rekommenderas) eller i ett eget CI-jobb?
