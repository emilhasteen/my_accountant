---
id: minne/avstamningar
titel: Avstämningskonton, utdrag och godkända avstämningar per bolag
status: utkast
beroenden: [karna/avstamning, data/schema, minne/foretagsprofil, minne/arenden]
äger:
  - src/my_accountant/memory/reconciliations.py
  - migrations/versions/*_avstamningar.py
  - tests/memory/test_reconciliations.py
kontext:
  - docs/adr/0009-fortnox-ar-master.md
  - docs/adr/0015-appen-ar-aldrig-master.md
  - specs/karna/avstamning.md
  - docs/ordlista.md
ensam: true
---

# Lagrade avstämningar

## Mål

Varje bolag har en lista över vad som ska stämmas av, och varje period har sina inlästa
utdrag, sin avstämning och sitt godkännande. Det går att se i efterhand vad som jämfördes,
vad avvikelsen berodde på och vem som godkände.

## Checklista

- Vem: `mcp/avstamning` och `mcp/avstamning-i-kalendern`.
- Startar: ett anrop från ett MCP-verktyg.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: läses ur företagsprofilen för periodens sista dag.
- Lagregler: inga egna. Appen är inget arkiv: kontoutdrag och reskontralistor som
  bokföringen kräver ska finnas i Fortnox (ADR 0015).
  Att verifiera: om en godkänd avstämning i sig är räkenskapsinformation som ska bevaras i
  sju år (BFL 1 kap. 2 § 9 och 7 kap. 2 §). Stäm av med revisor.
- Oåterkalleligt: migreringen i produktion. Noden kör den bara mot testdatabaser. Ett
  godkännande kan tas tillbaka.
- Test: scenarierna mot riktig Postgres. Invarianter: ett inläst utdrag ändras aldrig, bara
  ersätts av en ny version, inget syns för en annan tenant, och en godkänd avstämning räknas
  alltid fram till samma siffror igen ur det som sparats.

## Gränssnitt

- `ReconciliationStore`, i en `tenant_session`:
  - `accounts()`, `set_account(...)` och `end_account(id, last_day)`. Ett konto som har
    avstämningar avslutas och tas aldrig bort.
  - `add_statement(account, source, statement, file_name, by)` och
    `add_subledger(account, subledger, file_name, by)`. `source` är `BANK` eller `BOOK`.
    Flera utdrag för samma period fogas ihop om det ena börjar där det andra slutar, både i
    dag och saldo. Överlappar de ersätts det gamla av en ny version.
  - `reconciliation(account, period)`: räknas fram ur de gällande versionerna. `status` är
    `MISSING` (något underlag saknas, med vilket), `DIFFERS`, `EXPLAINED`, `BALANCED`,
    `APPROVED` eller `CHANGED`.
  - `pair(...)`, `explain(account, period, text, case_number?, by)`, `approve(...)` och
    `withdraw(...)`.
- Ett godkännande gäller siffrorna som visades. Ändras ett underlag efteråt blir statusen
  `CHANGED`, och perioden måste godkännas igen. En avvikelse utan förklaring kan inte
  godkännas (`UNEXPLAINED_DIFFERENCE`).
- En förklaring kan peka på ett ärende med dess `number` i `minne/arenden`.
- Bokföringens sida är huvudbokens rader för kontot. De sparas som ett inläst utdrag och
  skrivs aldrig i kopian av Fortnox, som bara hämtningen skriver.
- Bankens kontonummer sparas inte, bara namnet som Emil har gett kontot.
- Inget skrivs till Fortnox.

## Utanför

- Originalfilerna. Bara det tolkade innehållet och filens namn sparas.
- Bokföringens sida ur kopian. När `fortnox/hamtning` har ingående balanser läggs kopian
  till som källa, och inläst huvudbok behövs inte längre.

## Öppna frågor

1. Var kommer bokföringens siffror ifrån innan Fortnox är kopplat? A) Emil tar ut
   huvudboken för kontot ur Fortnox och lägger in den som en fil, och hämtningen tar över
   när den finns (rekommenderas), B) avstämningen väntar på `fortnox/hamtning`.
