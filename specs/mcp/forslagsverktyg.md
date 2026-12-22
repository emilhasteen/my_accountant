---
id: mcp/forslagsverktyg
titel: MCP-verktyg för förslag och godkännande
status: utkast
beroenden: [mcp/lasverktyg, fortnox/outbox]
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
med ett ord. Först då går verifikationen till outboxen.

## Checklista

- Vem: Emil och agentgraferna.
- Lagregler: BFL 5 kap. 11 §: varje förslag sparar modell, promptversion,
  indata-hash, verktygsanrop och vem som godkände.
- Oåterkalleligt: godkännandet leder till bokföring i Fortnox.
- Test: ett förslag utan godkännande når aldrig outboxen.

## Öppna frågor

1. Ska ett godkännande kunna ångras innan outboxen skickat? A) ja, inom en kort
   tid (rekommenderas), B) nej.
