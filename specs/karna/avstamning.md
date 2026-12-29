---
id: karna/avstamning
titel: Avstämning av bankkonton och reskontror mot bokföringen
status: utkast
beroenden: [karna/pengar, karna/konton, karna/perioder]
äger:
  - src/my_accountant/ledger/reconciliation.py
  - tests/ledger/test_reconciliation.py
kontext: [regelverk/bokforingslagen.md, docs/ordlista.md]
ensam: false
---

# Avstämningen i kärnan

## Mål

Kärnan jämför bokföringen med en extern källa per den sista dagen i en period: ett
bankkonto mot kontoutdraget, och kund- och leverantörsreskontran mot sina konton. Den säger
om det stämmer på öret, hur stor avvikelsen är och vilka rader den beror på. Koden är ren
och utan I/O. Ingen LLM räknar.

## Checklista

- Vem: `mcp/avstamning`, senare agentgraferna.
- Startar: ett anrop med underlagen för en period.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: bankkonton stäms av på samma sätt med båda metoderna. Med
  faktureringsmetoden stäms reskontrorna av varje period. Med kontantmetoden är obetalda
  fakturor inte bokförda under året, så där stäms de bara av per räkenskapsårets sista dag.
- Lagregler: tillgångar och skulder ska specificeras i en sidoordnad bokföring i den
  utsträckning som behövs för kontroll och överblick (BFL 5 kap. 4 §), och det ska gå att
  kontrollera att bokföringen är fullständig (BFL 5 kap. 1 §). Kontantmetoden: R-BFL-03.
  Lagen säger inte att avstämningen ska göras varje månad. Det är Emils val.
- Oåterkalleligt: inget.
- Test: scenarierna plus invarianter: avvikelsen är alltid summan av de omatchade raderna
  plus skillnaden vid periodens början, varje rad matchas högst en gång, matchningen beror
  inte på radernas ordning i filen, och ett underlag som inte går ihop ger aldrig ett resultat.

## Gränssnitt

- `ReconciliationAccount`: `id`, `kind` (`BANK`, `RECEIVABLES`, `PAYABLES`), `name`,
  `accounts`, `interval` (`MONTH`, `QUARTER`, `YEAR`), `valid_from`, `valid_to`. `BANK` har
  exakt ett konto, som 1930 eller 1940, och är vilket konto som helst med ett externt
  utdrag: checkkonto, sparkonto, skogskonto eller skattekonto. En reskontra kan höra till
  flera konton. Kontona väljs per bolag och är aldrig inbyggda i koden.
- `Statement`: ett utdrag för ett konto med `start`, `end`, `opening`, `closing` och
  `rows` (`date`, `text`, `amount`, `balance?`). Samma typ används för bankens
  kontoutdrag och för kontot i huvudboken. Underkänns med:
  - `DOES_NOT_ADD_UP`: ingående saldo plus raderna är inte utgående saldo, eller ett saldo
    på en rad stämmer inte. Felet anger beloppet som skiljer och första felande raden.
  - `DATE_OUTSIDE_STATEMENT`: en rad ligger utanför utdragets dagar.
- `Subledger`: `kind`, `as_of`, `total` och `rows` (`counterparty`, `invoice`, `remaining`,
  `due_date?`). Kreditfakturor är negativa. `DOES_NOT_ADD_UP` om raderna inte ger summan,
  och `WRONG_DATE` om `as_of` inte är periodens sista dag.
- `reconcile_bank(bank, book, carried, pairs) -> BankReconciliation`:
  - Rader matchas en mot en på samma belopp och högst `MATCH_DAYS` (5) dagars skillnad,
    närmast i tid först. `pairs` är grupper som en människa har valt, till exempel en
    klumpsumma från Bankgirot mot flera bokförda rader. Grupperna måste ha samma summa.
  - `carried` är omatchade rader från förra avstämningen. En betalning som bokfördes i
    januari men drogs i februari försvinner då av sig själv.
  - Resultat: båda saldona, `difference` (bank minus bokföring), `only_in_bank`,
    `only_in_book` och `opening_difference`.
- `reconcile_subledger(subledger, book_balance) -> SubledgerReconciliation`: summan mot
  kontonas saldo tillsammans, med tecknet vänt för leverantörsskulder.
- `due_accounts(accounts, periods, method) -> ...`: vad som ska stämmas av för en månad.
  Kvartal och år hör till den sista månaden i kvartalet respektive räkenskapsåret.
- Saldot i bokföringen är alltid ingående balans plus periodens rader. Saknas ingående
  balans blir det felet `OPENING_BALANCE_MISSING`, aldrig noll.

## Utanför

- Att läsa filer och tolka format (`mcp/avstamning`).
- Lagring (`minne/avstamningar`) och kalendern (`mcp/avstamning-i-kalendern`).
- Att föreslå verifikationer för rader som saknas i bokföringen (`agenter/fler-grafer`).
- Konton i utländsk valuta. De avvisas.
- Att peka ut vilken faktura som gör att reskontran skiljer sig från kontot.

## Öppna frågor

1. Hur djupt stäms banken av? A) saldot, och rad för rad så att avvikelsen får en
   förklaring (rekommenderas), B) bara saldot.
