---
id: fortnox/hamtning
titel: Hämta bokföringen från Fortnox till kopian
status: utkast
beroenden: [fortnox/adapter, data/schema]
äger:
  - src/my_accountant/fortnox/fetch.py
  - tests/fortnox/test_fetch.py
kontext: [docs/adr/0009-fortnox-ar-master.md, docs/adr/0018-appen-skriver-aldrig-till-fortnox.md, docs/arkitektur.md]
ensam: false
---

# Hämtningen från Fortnox

## Mål

Allt som är bokfört i Fortnox hämtas till kopian, oavsett om det bokfördes via appen
eller direkt i Fortnox. Fortnox är master, och appen skriver aldrig dit (ADR 0018). En
verifikation som har exporterats (`fortnox/sie-export`) känns igen på sin referens och får
sitt nummer.

## Checklista

- Vem: Emil via Claude, för det bolag som anslutningen gäller.
- Startar: bara när Emil ber om det. Inget schema, och appen hämtar aldrig på egen hand,
  inte heller före ett förslag eller en export.
- Bolagsformer och bokföringsmetod: samma för alla.
- Lagregler: inga egna.
- Oåterkalleligt: inget. Kopian kan byggas om.
- Test: inspelade Fortnox-svar; en avbruten hämtning lämnar kopian som den var.

## Gränssnitt

- Hämtningen läser en SIE 4-fil per räkenskapsår ur Fortnox API, i stället för en
  verifikation i taget. Låst period och kopplade underlag läses för sig.
- Raderna är de som gäller nu: strukna rader (`#BTRANS`) är inte med, och tillagda
  (`#RTRANS`) räknas en gång.
- `LedgerCopy.opening_balances(financial_year)`: konto till belopp, debet minus kredit. Har
  året inte hämtats, eller saknar filen alla `#IB`, blir det ett fel och aldrig noll. Det
  går att skilja de två fallen åt. Finns det `#IB` är ett konto utan rad noll.
- `LedgerCopy.account_rows(financial_year, account, start, end)`: bokföringsdag, text (radens,
  annars verifikationens), belopp (debet minus kredit) och verifikationsnummer, i ordning
  efter dag och nummer.
- `LedgerCopy.complete_as_of(financial_year)`: när året senast hämtades helt. Dagar därefter
  är okända, inte tomma.
- Avstämningen (`minne/avstamningar`) får kopian som källa i en egen ändring efteråt, och
  jämför själv årets ingående balans med förra årets utgående.
- En hämtning gäller ett bolag, det i sessionen. Det finns ingen hämtning för alla bolag.
- Allt som bygger på kopian visar när den senast hämtades. Behövs färskare uppgifter säger
  svaret det och Emil avgör.
- Kopplingen använder ett servicekonto (`fortnox/adapter`).

## Utanför

- Kund- och leverantörsreskontran. De finns inte i SIE och blir en egen nod om fråga 2
  besvaras med A. Avstämningen läser dem från fil så länge.

## Att verifiera mot Fortnox

- Hur ingående balanser ser ut i ett nytt år innan det förra är avslutat.
- Vilka behörigheter som krävs för låst period och kopplade underlag.

## Öppna frågor

1. Hur långt tillbaka? A) alla räkenskapsår som finns i Fortnox (rekommenderas),
   B) innevarande och föregående år.
2. Vad mer än verifikationer? A) kontoplan, räkenskapsår, låst period och kopplade
   underlag (rekommenderas), B) även kunder, leverantörer och fakturor från början.
3. En verifikation har försvunnit i Fortnox. A) den markeras som borttagen i kopian
   och du får veta det (rekommenderas), B) den tas bort utan besked.
4. Vilket bolag kopplas först? A) testbolaget AGABTEST, och riktiga bolag när hämtningen
   stämmer på öret (rekommenderas), B) ett riktigt bolag direkt.
