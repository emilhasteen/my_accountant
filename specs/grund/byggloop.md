---
id: grund/byggloop
titel: Byggloopen med specgraf, grindar och hooks
status: byggd
beroenden: []
äger:
  - tools/bygg.py
  - tools/byggloop/**
  - tests/tools/test_byggloop.py
  - .claude/**
  - .github/workflows/grind.yml
kontext: [docs/byggloopen.md, docs/adr/0006-byggloopen.md]
ensam: true
---

# Byggloopen

## Mål

Claude Code bygger appen nod för nod: väljer en nod som är klar för bygg, skriver
tester först, implementerar tills grinden är grön och öppnar en PR. Den här noden
seedades för hand och är den enda som inte byggdes av loopen själv.

## Checklista

- Vem: Emil, via `/bygg` i Claude Code.
- Startar: `/bygg`, `/bygg <nod>`, `/bygg --parallel N`, `/bygg ny`, `/bygg förfina`.
- Bolagsformer och bokföringsmetod: berörs inte.
- Lagregler: inga.
- Oåterkalleligt: inget. Merge görs av Emil.
- Test: `tests/tools/test_byggloop.py` binder `byggloop.feature`.

## Gränssnitt

- `python3 tools/bygg.py status | kontrollera | nasta | reservera | starta | fas |
  grind | varv | byggd | slapp | kostnad | ide | hook`
- `make gate`
- Specformatet i `specs/README.md`.

## Utanför

- Mergekö: GitHub erbjuder den inte för alla privata repon. Tills vidare kräver
  `main` att grenen är uppdaterad innan merge, och CI kör grinden igen.
