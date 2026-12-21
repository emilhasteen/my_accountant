---
id: minne/foretagsprofil
titel: Företagsprofil per tenant med godkända ändringar
status: utkast
beroenden: [regelverk/foretagsprofil, data/schema]
äger:
  - src/my_accountant/memory/profile.py
  - tests/memory/test_profile.py
kontext: [docs/adr/0007-minne-per-tenant.md]
ensam: false
---

# Företagsprofil per tenant

## Mål

Varje tenant har en företagsprofil på svenska enligt mallen, versionerad i
databasen bakom RLS. Agenten läser den som kontext och föreslår ändringar;
Emil godkänner varje ändring.

## Checklista

- Vem: agentgraferna läser; Emil godkänner.
- Lagregler: inga egna.
- Oåterkalleligt: inget. Varje version sparas.
- Test: en föreslagen ändring syns inte för agenten förrän den är godkänd.

## Öppna frågor

1. Väntar på svaren i `regelverk/foretagsprofil`.
