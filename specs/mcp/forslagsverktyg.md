---
id: mcp/forslagsverktyg
titel: MCP-verktyg för förslag och godkännande
status: utkast
beroenden: [mcp/lasverktyg, mcp/bolagskod, data/schema, karna/konteringstabell]
äger:
  - src/my_accountant/mcp/proposal_tools.py
  - migrations/versions/*_forslag.py
  - tests/mcp/test_proposal_tools.py
kontext:
  - docs/arkitektur.md
  - regelverk/README.md
  - docs/adr/0020-filen-och-konteringen-ar-allt-appen-lamnar.md
ensam: true
---

# MCP-förslagsverktyg

## Mål

Agenten skapar förslag med underlag, regelhänvisning och konfidens. Hela konteringen visas
i chatten som en tabell (`karna/konteringstabell`), och Emil godkänner med ett ord. Först då köas
verifikationen för export som SIE-fil (`fortnox/sie-export`). Inget skrivs till Fortnox.
Bolagets namn står överst i det som Emil godkänner, och godkännandet gäller bara det bolag
som chattens bolagskod pekar ut (ADR 0021).

## Checklista

- Vem: Emil och agentgraferna.
- Lagregler: BFL 5 kap. 11 §: varje förslag sparar modell, promptversion,
  indata-hash, verktygsanrop och vem som godkände.
- Oåterkalleligt: inget i appen. Det godkända exporteras, och Emil läser in det i Fortnox.
- Test: ett förslag utan godkännande når aldrig kön, och det som köas är exakt den kontering
  som Emil såg.

## Gränssnitt

- Ett godkännande kan ångras tills verifikationen har exporterats. Den lämnar då kön utan
  att raden tas bort, och vem som ångrade och när sparas. Efter exporten nekas det, och
  svaret säger varför.
