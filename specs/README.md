# Specar: byggrafen

Varje byggnod är en fil `specs/<område>/<nod>.md` med en header, och en fil
`specs/<område>/<nod>.feature` med acceptanstester i Gherkin på svenska.
Headrarna är byggrafen. Git är sanningen. Skriv `python3 tools/bygg.py status`
för att se grafen grupperad efter status.

## Status

| Status | Betyder | Kräver |
|---|---|---|
| `idé` | en mening, inget mer. Byggs aldrig | `id`, `titel`, `status` |
| `utkast` | förfinas med `/bygg förfina`. Byggs aldrig | alla nycklar och en `.feature` (får vara ofullständig) |
| `klar för bygg` | checklistan är besvarad, Emil har godkänt specen | minst ett scenario, `äger` ifylld, ingen rubrik `## Öppna frågor` |
| `byggd` | koden är mergad | alla beroenden byggda, filerna i `äger` finns, ett test binder `.feature` |

Loopen väljer bara noder som är `klar för bygg` och vars beroenden är `byggd`.
Att en nod körs just nu står i körningstillståndet, inte i specen.

## Header

```
---
id: karna/verifikation          # samma som sökvägen under specs/, utan .md
titel: Verifikationer med dubbel bokföring
status: klar för bygg           # idé | utkast | klar för bygg | byggd
beroenden: [karna/pengar, karna/konton]
äger:                           # filer och globbar som bara den här noden ändrar
  - src/my_accountant/ledger/voucher.py
  - tests/ledger/test_voucher.py
kontext: [regelverk/README.md]  # det byggaren läser utöver CLAUDE.md
ensam: false                    # true: körs bara när inget annat körs
---
```

`**` matchar över mappar, `*` inom en mapp. Gemensamma filer som alla noder får
ändra: `pyproject.toml`, `uv.lock`, `tests/conftest.py`.

## Brödtext

Nuläge, inte logg. Rubrikerna i den här ordningen:

1. `## Mål`: vad noden gör, i ett stycke.
2. `## Checklista`: vem använder det, vad startar det, bolagsformer, bokföringsmetod,
   lagregler, vad som är oåterkalleligt, hur det testas.
3. `## Gränssnitt`: det andra noder får använda.
4. `## Utanför`: det noden medvetet inte gör.
5. `## Öppna frågor`: bara i `utkast`, en numrerad fråga per punkt.

## Lägga till noder

- `/bygg ny <beskrivning>`: ett utkast med flervalsfrågor, sedan en spec-PR.
- `/bygg ny --idé` följt av en lista: en `idé`-spec per rad i en enda PR, utan
  frågor och utan kod. Samma sak från terminalen:
  `python3 tools/bygg.py ide --omrade mcp < lista.txt`.
- `/bygg förfina <nod>` eller `/bygg förfina alla`: idé → utkast → klar för bygg,
  utan att bygga.
- För hand: skriv filerna enligt formatet ovan. CI validerar dem.

## Områden

| Område | Byggordning i designdokumentet |
|---|---|
| `grund/` | byggloopen och CI-grindarna |
| `regelverk/` | 1. Regelverk och spec |
| `karna/` | 2. Bokföringskärnan |
| `data/`, `api/` | 3. Databas och API |
| `fortnox/` | 4. Fortnox-adaptern |
| `mcp/` | 5. MCP-servern |
| `minne/` | minne per tenant ([ADR 0007](../docs/adr/0007-minne-per-tenant.md)) |
| `agenter/` | 6–7. Agentgraferna |
| `drift/` | servern som appen körs på ([ADR 0014](../docs/adr/0014-en-server-i-sverige.md)) |
