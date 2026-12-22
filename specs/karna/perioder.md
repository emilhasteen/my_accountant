---
id: karna/perioder
titel: Räkenskapsår, perioder och låsning
status: klar för bygg
beroenden: [karna/rattelse]
äger:
  - src/my_accountant/ledger/company.py
  - src/my_accountant/ledger/periods.py
  - tests/ledger/test_periods.py
kontext: [regelverk/README.md, docs/ordlista.md, docs/verifiering.md]
ensam: false
---

# Räkenskapsår, perioder och låsning

## Mål

Varje verifikation hör till ett räkenskapsår och en period. En låst period tar inte
emot nya verifikationer; en rättelse av något i en låst period bokförs i en öppen.

## Checklista

- Vem: kärnan; periodbokslutet och årsbokslutet låser.
- Startar: när ett räkenskapsår öppnas och vid varje bokföring.
- Bolagsformer: enskild firma har kalenderår. AB får ha brutet räkenskapsår.
- Bokföringsmetod: lagras per räkenskapsår i `karna/bokforingsmetod`, inte här.
- Lagregler: BFL 3 kap. 1 § (tolv kalendermånader, kalenderår för fysiska personer),
  3 kap. 3 § (kortare tid än tolv månader eller högst arton när bokföringsskyldigheten
  inträder eller året läggs om, kortare när den upphör).
- Oåterkalleligt: låsning av period och år. En låst period kan aldrig låsas upp.
  Godkännandet ligger i flödet som låser.
- Test: scenarierna plus egenskapstest: varje dag i ett räkenskapsår hör till exakt en
  period, och för slumpade låsningar och verifikationer godkänns ingen
  verifikation vars bokföringsdag ligger i en låst period.

## Gränssnitt

- `CompanyForm` i `company.py`: `AB`, `EF`.
- `FinancialYear(start, end, company_form, deviation=None)`. Ett ogiltigt år går inte
  att skapa (`ValueError`):
  - utan `deviation` är året exakt tolv kalendermånader,
  - `YearDeviation.STARTED` (bokföringsskyldigheten inträder) och `CHANGED` (året läggs
    om) tillåter kortare tid än tolv månader eller högst arton,
  - `YearDeviation.CEASED` (bokföringsskyldigheten upphör) tillåter bara kortare tid,
  - året börjar den första i en månad utom vid `STARTED`, och slutar den sista i en
    månad utom vid `CEASED`,
  - för `EF` börjar året 1 januari utom vid `STARTED` och `CHANGED`, och slutar
    31 december utom vid `CEASED`.
- `Period(year, month)`: en kalendermånad. Kvartal är en summering av perioder.
- `FinancialYear.periods()` i datumordning. Första och sista perioden kan vara
  kortare än en månad.
- `AccountingPeriods(years)`: ett bolags räkenskapsår i följd, utan glapp eller
  överlapp (`ValueError`). Inget år får följa på ett år med `CEASED`.
  - `lock(period)` och `lock_year(year)`. Perioder låses i ordning inom sitt
    räkenskapsår, annars `ValueError`. Ett nytt år får låsas period för period medan
    det förra väntar på bokslut. Det finns ingen metod för att låsa upp.
  - `is_locked(period)`.
  - `check(voucher) -> PeriodError | None`. Bokföringsdagen avgör, inte
    transaktionsdagen. Felkoder: `PERIOD_LOCKED` och `OUTSIDE_FINANCIAL_YEAR`.
- `PeriodError(code, message, next_open_day)`: svenskt meddelande, och närmaste öppna
  dag efter bokföringsdagen om det finns någon, så att agenten kan föreslå den.

## Utanför

- Var låsningen sparas. Fortnox är master för låsta perioder (ADR 0009), och
  `data/schema` anropar `check` innan en verifikation köas.
- Tillstånd från Skatteverket: omläggning till brutet år (BFL 3 kap. 6 §) och annat
  tolvmånadersår för enskild firma (3 kap. 2 §).
- Gemensamt räkenskapsår i en koncern (BFL 3 kap. 5 §).
