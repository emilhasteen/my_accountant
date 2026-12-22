---
id: mcp/lasverktyg
titel: MCP-läsverktyg för saldon, rapporter och verifikationer
status: utkast
beroenden: [api/grund]
äger:
  - src/my_accountant/mcp/server.py
  - src/my_accountant/mcp/read_tools.py
  - tests/mcp/test_read_tools.py
kontext: [docs/arkitektur.md, docs/adr/0012-extern-inloggning.md]
ensam: false
---

# MCP-läsverktyg

## Mål

Emil kan fråga Claude om valfri tenant han har roll i och få rätt svar: saldo på
ett konto, balans- och resultaträkning, sök verifikationer.

## Checklista

- Vem: Emil via Claude Desktop eller Claude Code.
- Lagregler: inga.
- Oåterkalleligt: inget. Verktygen läser bara.
- Test: verktygen tar inget tenant-id; tenant kommer från sessionen.

## Gränssnitt

- Servern svarar på `/bolag/{tenant_id}/mcp`, en anslutning i Claude per bolag
  (ADR 0012), och använder inloggning, roller och idempotens ur `api/grund`.
- En chatt gäller ett bolag. Emil väljer bolagets anslutning i chatten och öppnar en ny
  chatt för ett annat bolag. Är flera bolags anslutningar på i samma chatt frågar Claude
  vilket som gäller innan något verktyg används. Det står i serverns instruktioner.
- Varje svar anger bolagets namn, så att fel bolag syns direkt.

## Öppna frågor

1. Vilka verktyg behövs först? A) saldo, sök och visa verifikation (rekommenderas),
   B) även balans- och resultaträkning.
