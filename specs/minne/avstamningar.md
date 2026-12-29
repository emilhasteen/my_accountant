---
id: minne/avstamningar
titel: Avstämningskonton, utdrag och godkända avstämningar per bolag
status: byggd
beroenden: [karna/avstamning, data/schema, minne/foretagsprofil, minne/arenden]
äger:
  - src/my_accountant/memory/reconciliations.py
  - migrations/versions/*_avstamningar.py
  - tests/memory/test_reconciliations.py
  - src/my_accountant/ledger/reconciliation.py
  - tests/ledger/test_reconciliation.py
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
- Test: scenarierna mot riktig Postgres. Invarianter: ett inläst underlag kan inte
  ändras i databasen, inget syns för en annan tenant, hur ett utdrag delas upp i filer ändrar
  inte resultatet, och en godkänd avstämning har samma siffror så länge inget läggs till.

## Gränssnitt

- `ReconciliationStore(conn, financial_years)`, i en `tenant_session`. Räkenskapsåren kommer
  från den som anropar, som för kalendern.

### Konton och underlag

- `accounts()`, `add_account(...)` och `end_account(id, last_day, by)`. Ett bokföringskonto
  kan bara höra till ett avstämningskonto åt gången (`ACCOUNT_TAKEN`). Byte av intervall är
  att avsluta och lägga till ett nytt. Ett konto som lades in av misstag avslutas före sin
  första dag och försvinner då ur listan. `add_account` tar också en sista dag, så att ett
  konto för en tidigare period kan läggas in före ett som redan finns.
- Ett konto som avslutas mitt i ett kvartal eller år får en sista avstämning per sin sista
  dag, i den månaden. `due_accounts` i kärnan ändras så. Med kontantmetoden gäller det bara
  bankkonton.
- Ett konto stäms aldrig av före bolagets första dag eller efter dess sista. Startar eller
  upphör bolaget mitt i en period omfattar den bara bolagets egna dagar, och bolagets sista
  dag räknas som kontots sista dag.
- `add_bank_statement(id, statement, file_name, by)`, `add_book_statement(konto, statement,
  file_name, by)` och `add_subledger(id, subledger, file_name, by)`. En reskontra som inte
  gäller en periods sista dag nekas (`WRONG_DATE`). För en reskontra räcker det att
  huvudboken omfattar periodens sista dag.
- Utdragen för ett konto bildar en tidslinje. Gäller två utdrag samma dag gäller det som
  lades in senast för den dagen, och det äldre fortfarande för sina övriga dagar. Ett
  utdrag får alltså täcka flera perioder eller en del av en.
- Bokföringens sida är huvudbokens rader för kontot, som Emil tar ut som en fil ur Fortnox
  tills hämtningen finns. De sparas som ett inläst utdrag och skrivs aldrig i kopian av
  Fortnox, som bara hämtningen skriver.
- Bankens kontonummer sparas inte, bara namnet som Emil har gett kontot.

### Avstämningen

- `reconciliation(id, month)`: räknas fram vid varje anrop. `month` är periodens sista månad.
  En månad då kontot inte ska stämmas av ger `NOT_DUE`. Omatchade rader följer med från
  kontots förra period. Perioden är hela månaden, kvartalet eller räkenskapsåret, men aldrig
  utanför dagarna då kontot gäller.
- `status`:
  - `MISSING`: dagar som inget underlag täcker, eller två utdrag i perioden där det enas
    slutsaldo inte är det andras ingående. `missing` säger vilket underlag och vilka dagar.
  - `BALANCED`, `DIFFERS` eller `EXPLAINED`.
  - `APPROVED`, eller `CHANGED` när siffrorna inte längre är de som godkändes.
- `figures`: en kort kod för siffrorna och de omatchade raderna. `explain` och `approve` tar
  koden som visades. Har något ändrats sedan dess blir det `OUTDATED`.
- `pair(id, month, group, by)` och `unpair(group_id, by)`. En grupp vars rader inte längre
  finns räknas inte.
- `explain(id, month, figures, text, case_number?, by)`: gäller så länge siffrorna är
  desamma, och kan peka på ett ärende med dess `number` i `minne/arenden`.
- `approve(id, month, figures, by)` och `withdraw(id, month, by)`. En avvikelse utan
  förklaring kan inte godkännas (`UNEXPLAINED_DIFFERENCE`), inte heller en period där
  underlag saknas (`INCOMPLETE`). Siffrorna sparas i godkännandet, med vem och när.
- Allt läggs till och inget ändras eller raderas. Rollen `app` får bara läsa och lägga till.
- Inget skrivs till Fortnox.

## Utanför

- Originalfilerna. Bara det tolkade innehållet och filens namn sparas.
- Bokföringens sida ur kopian. När `fortnox/hamtning` har ingående balanser läggs kopian
  till som källa, och inläst huvudbok behövs inte längre.
