---
id: karna/avstamning
titel: Avstämning av bankkonton och reskontror mot bokföringen
status: byggd
beroenden: [karna/pengar, karna/konton, karna/perioder, karna/kalender, karna/regelmotor]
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
  `rows`. En `Row` har `date`, `text`, `amount` och `balance` om filen har det. Raderna får
  stå med den äldsta eller den nyaste först. Samma typ används för bankens kontoutdrag och
  för kontot i huvudboken, där beloppet är debet minus kredit. Underkänns med:
  - `DOES_NOT_ADD_UP`: ingående saldo plus raderna är inte utgående saldo, eller ett saldo
    på en rad stämmer inte. Felet har `difference`, det som underlaget säger minus det som
    raderna ger, och första felande raden.
  - `DATE_OUTSIDE_STATEMENT`: en rad ligger utanför utdragets dagar.
- `book_statement(start, end, opening, rows)`: huvudbokens utdrag när bara ingående balans
  och rader är kända. Saknas ingående balans blir det `OPENING_BALANCE_MISSING`, aldrig noll.
- `Subledger`: `kind`, `as_of`, `total` och `rows` (`counterparty`, `invoice`, `remaining`,
  `due_date?`). Summan är positiv både för fordringar och skulder, och kreditfakturor är
  negativa. `DOES_NOT_ADD_UP` om raderna inte ger summan.
- `reconcile_bank(bank, book, carried, groups) -> BankReconciliation`:
  - Rader matchas en mot en på samma belopp och högst `MATCH_DAYS` (5) dagars skillnad,
    närmast i tid först.
  - `groups` är rader som en människa har parat ihop (`Group`), till exempel en klumpsumma
    från Bankgirot mot flera bokförda rader, eller en felbetalning och dess återbetalning på
    samma sida. Olika summor ger `UNEQUAL_GROUP`, och en rad som inte finns `UNKNOWN_ROW`.
  - `carried` är omatchade rader (`Unmatched`) från förra avstämningen. En betalning som
    bokfördes i januari men drogs i februari försvinner då av sig själv.
  - Resultat: `bank_balance`, `book_balance`, `difference` (bank minus bokföring),
    `unmatched` (`in_bank` och `in_book`) och `opening_difference`: det som skilde redan
    vid periodens början och som `carried` inte förklarar.
- `reconcile_subledger(subledger, book) -> SubledgerReconciliation`: summan mot kontonas
  saldo tillsammans, med ett utdrag per konto och tecknet vänt för leverantörsskulder.
- `is_balanced`: avvikelsen är noll och inga rader är omatchade. Två fel som tar ut varandra
  räknas alltså inte som avstämt.
- Båda sidor måste gälla samma dagar, annars blir det `WRONG_DATE`. Att dagarna är periodens
  egna svarar den som anropar för (`minne/avstamningar`).
- `due_accounts(accounts, month, financial_years, method) -> list[ReconciliationAccount]`:
  vad som ska stämmas av per månadens slut. Kvartal är kalenderkvartal. Kvartal och år hör
  till sin sista månad.

## Utanför

- Att läsa filer och tolka format (`mcp/avstamning`).
- Lagring (`minne/avstamningar`) och kalendern (`mcp/avstamning-i-kalendern`).
- Att föreslå verifikationer för rader som saknas i bokföringen (`agenter/fler-grafer`).
- Konton i utländsk valuta. `mcp/avstamning` avvisar dem.
- Att peka ut vilken faktura som gör att reskontran skiljer sig från kontot.
