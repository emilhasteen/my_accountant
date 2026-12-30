---
id: fortnox/hamtning
titel: Hämta ett bolags bokföring från Fortnox på begäran
status: byggd
beroenden: [fortnox/adapter, data/schema, mcp/lasverktyg, minne/foretagsprofil]
äger:
  - src/my_accountant/fortnox/fetch.py
  - src/my_accountant/fortnox/sie_reader.py
  - src/my_accountant/mcp/fetch_tools.py
  - src/my_accountant/db/copy.py
  - src/my_accountant/api/config.py
  - migrations/versions/*_hamtning.py
  - drift/compose.yaml
  - drift/databas.sh
  - drift/uppdatera
  - drift/exempel.env
  - drift/README.md
  - tests/fortnox/test_fetch.py
  - tests/fortnox/test_sie_reader.py
  - tests/db/test_database.py
  - tests/drift/test_drift.py
kontext:
  - docs/adr/0009-fortnox-ar-master.md
  - docs/adr/0018-appen-skriver-aldrig-till-fortnox.md
  - specs/fortnox/adapter.md
  - specs/data/schema.md
ensam: true
---

# Hämtningen från Fortnox

## Mål

Emil ber Claude hämta bokföringen för ett bolag. Allt som är bokfört i Fortnox läses till
kopian, oavsett om det kom via appen eller bokfördes direkt där. Appen skriver aldrig till
Fortnox (ADR 0018).

## Checklista

- Vem: Emil via Claude, som ansvarig i det bolag som anslutningen gäller.
- Startar: bara när Emil ber om det. Inget schema, och appen hämtar aldrig på egen hand,
  inte heller före ett förslag eller en export.
- Bolagsformer: AB och enskild firma. Bolagsformen kommer ur företagsprofilen, och saknas den
  blir felet `PROFILE_MISSING`.
- Bokföringsmetod: berörs inte. Det som är bokfört hämtas.
- Lagregler: räkenskapsårets längd (BFL 3 kap. 1 och 3 §§), genom kärnan.
- Oåterkalleligt: migreringen i produktion. Kopian kan alltid byggas om.
- Test: ett låtsat Fortnox med SIE-filer. Invarianter: en hämtad kopia stämmer på öret med
  filens utgående balanser och resultat, samma hämtning igen ändrar ingenting, och en
  hämtning som misslyckas ändrar ingenting.

## Gränssnitt

### Verktyget

- `hamta_fran_fortnox(anrop_id)` hämtar alla räkenskapsår som finns i Fortnox, för bolaget i
  sessionen. Det finns ingen hämtning för flera bolag.
- Svaret säger när hämtningen gjordes, vilka år, hur många verifikationer som är nya eller
  ändrade, och vilka som har försvunnit i Fortnox, med nummer, dag och text.
- Pågår redan en hämtning för bolaget blir felet `FETCH_RUNNING`.
- Allt som bygger på kopian visar när den senast hämtades. Behövs färskare uppgifter säger
  svaret det, och Emil avgör.

### Det som läses

- `financialyears`, sedan en SIE 4-fil per år (`sie/4?financialyear=<id>`),
  `settings/lockedperiod` och `voucherfileconnections` per år.
- Ur filen: kontoplan med namn, ingående balanser och verifikationer med rader. Raderna är
  de som gäller nu: strukna rader (`#BTRANS`) är inte med, och tillagda (`#RTRANS`) räknas en
  gång. Fortnox skriver signaturen på den tillagda raden men inte på dess kopia (`#TRANS`), så
  signaturen jämförs inte. Teckentabellen är CP437. Organisationsnumret läses inte.
- Varje konto kontrolleras: ingående balans plus rader ska vara filens `#UB`, och raderna på
  ett resultatkonto ska vara `#RES`. Stämmer något inte sparas inget, och felet
  `DOES_NOT_ADD_UP` säger vilket år, konto och belopp.
- Ett år som inte är tolv månader får avvikelsen `STARTED` om det är det första i Fortnox,
  annars `CHANGED`. Ett år som kärnan ändå inte godtar stoppar hämtningen med `INVALID_YEAR`.
- Allt läses innan något sparas. Kopian ersätts i en transaktion.

### Kopian

- `LedgerCopy.opening_balances(financial_year)`: konto till belopp, debet minus kredit. Har
  året inte hämtats, eller saknar filen alla `#IB`, blir det två olika fel och aldrig noll.
  Finns det `#IB` är ett konto utan rad noll.
- `LedgerCopy.account_rows(financial_year, account, start, end)`: bokföringsdag, text (radens,
  annars verifikationens), belopp (debet minus kredit) och verifikationsnummer, i ordning
  efter dag och nummer.
- `LedgerCopy.complete_as_of(financial_year)`: när året senast hämtades helt. Dagar därefter
  är okända, inte tomma.
- `LedgerCopy.accounts(financial_year)`: kontonas nummer och namn.
- `LedgerCopy.has_attachment(financial_year, number)`: om ett underlag är kopplat i Fortnox.
- Den som har försvunnit i Fortnox markeras som borttagen och finns kvar i historiken.
- Bara databasrollen `sync` skriver i kopian. Den får en egen inloggning,
  `DATABASE_SYNC_URL`, som bara hämtningen använder. `drift/uppdatera` skapar den på en
  server som redan är igång.

## Att bekräfta med testbolaget AGABTEST

Riktiga bolag kopplas först när kopian av AGABTEST stämmer på öret med en SIE-fil som Emil
själv har tagit ut. Då kontrolleras också hur ingående balanser ser ut i ett nytt år innan
det förra är avslutat, och hur svaret för låst period ser ut när inget är låst.

## Utanför

- Kund- och leverantörsreskontran. De finns inte i SIE och blir en egen nod. Avstämningen
  läser dem från fil så länge.
- Att para ihop exporterade verifikationer med sina nummer (`fortnox/sie-export`).
- Att visa balanskontonas saldo och underlag i läsverktygen (`mcp/lasverktyg`), och att
  använda kopian i avstämningen (`minne/avstamningar`). De ändras i egna noder efteråt.
