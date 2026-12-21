---
id: minne/liknande-verifikationer
titel: Likhetssökning bland tenantens godkända verifikationer
status: utkast
beroenden: [data/schema]
äger:
  - src/my_accountant/memory/similar.py
  - tests/memory/test_similar.py
kontext: [docs/adr/0007-minne-per-tenant.md]
ensam: false
---

# Liknande verifikationer

## Mål

pgvector över tenantens egna godkända verifikationer, så att agenten kan visa
"liknande tidigare verifikationer" som underlag till ett förslag.

## Checklista

- Vem: agenten.
- Lagregler: inga.
- Oåterkalleligt: inget.
- Test: sökningen returnerar aldrig verifikationer från en annan tenant.

## Öppna frågor

1. Vilken embeddingmodell, och körs den i EU? Avgör med evals.
