---
id: minne/bokforingsmallar
titel: Bokföringsmallar ur upprepade godkännanden
status: utkast
beroenden: [data/schema, karna/verifikation]
äger:
  - src/my_accountant/memory/templates.py
  - tests/memory/test_templates.py
kontext: [docs/adr/0007-minne-per-tenant.md, docs/ordlista.md]
ensam: false
---

# Bokföringsmallar

## Mål

En mall säger hur en viss leverantör eller typ av underlag brukar bokföras hos en
tenant: konton, momskod och kostnadsställe. Mallar föreslås ur upprepade
godkännanden, är versionerade i Postgres och kan stängas av.

## Checklista

- Vem: agenten vid kontering; `mcp/bokfor-som-verifikation` sparar mallar.
- Lagregler: inga egna; moms räknas alltid av kärnan, aldrig ur mallen.
- Oåterkalleligt: inget.
- Test: en avstängd mall används aldrig; varje förslag som bygger på en mall
  anger mallens id och version.

## Öppna frågor

1. Hur många likadana godkännanden innan en mall föreslås? A) 3 (rekommenderas),
   B) 5, C) Emil skapar alla mallar själv.
