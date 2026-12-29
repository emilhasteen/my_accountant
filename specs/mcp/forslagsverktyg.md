---
id: mcp/forslagsverktyg
titel: MCP-verktyg för förslag och godkännande
status: utkast
beroenden: [mcp/lasverktyg, data/schema]
äger:
  - src/my_accountant/mcp/proposal_tools.py
  - migrations/versions/*_forslag.py
  - tests/mcp/test_proposal_tools.py
kontext: [docs/arkitektur.md, regelverk/README.md]
ensam: true
---

# MCP-förslagsverktyg

## Mål

Agenten skapar förslag med underlag, regelhänvisning och konfidens. Emil godkänner
med ett ord. Först då köas verifikationen för export som SIE-fil (`fortnox/sie-export`).

## Checklista

- Vem: Emil och agentgraferna.
- Lagregler: BFL 5 kap. 11 §: varje förslag sparar modell, promptversion,
  indata-hash, verktygsanrop och vem som godkände.
- Oåterkalleligt: inget i appen. Det godkända exporteras, och Emil läser in det i Fortnox.
- Test: ett förslag utan godkännande når aldrig kön.

## Öppna frågor

1. Ska ett godkännande kunna ångras innan verifikationen har exporterats? A) ja
   (rekommenderas), B) nej.
