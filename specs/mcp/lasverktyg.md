---
id: mcp/lasverktyg
titel: MCP-läsverktyg för saldon, rapporter och verifikationer
status: utkast
beroenden: [api/grund]
äger:
  - src/my_accountant/mcp/server.py
  - src/my_accountant/mcp/read_tools.py
  - tests/mcp/test_read_tools.py
kontext: [docs/arkitektur.md]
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

## Öppna frågor

1. Hur väljer Emil tenant i en session? A) ett verktyg `byt_bolag` som sätter
   sessionens tenant (rekommenderas), B) en MCP-server per tenant.
