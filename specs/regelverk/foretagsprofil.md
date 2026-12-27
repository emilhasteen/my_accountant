---
id: regelverk/foretagsprofil
titel: Mall för företagsprofilen per tenant
status: klar för bygg
beroenden: [regelverk/bokforingslagen, regelverk/frister]
äger:
  - regelverk/foretagsprofil.md
  - tests/regelverk/test_foretagsprofil.py
kontext: [regelverk/README.md, docs/adr/0007-minne-per-tenant.md, docs/ordlista.md]
ensam: false
---

# Mall för företagsprofilen

## Mål

`regelverk/foretagsprofil.md` säger vilka uppgifter en företagsprofil har, vad de styr och
vilka som är obligatoriska för varje bolagsform. Mallen ligger i repot och innehåller aldrig
uppgifter om ett bolag. Den ifyllda profilen är körtidsdata i databasen
(`minne/foretagsprofil`).

## Checklista

- Vem: byggaren, `minne/foretagsprofil` och `mcp/onboarding`, som frågar efter fälten.
- Startar: läses när en nod har den i `kontext`.
- Bolagsformer: AB och enskild firma. Mallen anger per fält vem det gäller.
- Bokföringsmetod: ett fält som kan ändras över tiden.
- Lagregler: inga egna. Ett fält som styr en regel pekar på den, till exempel `R-FRIST-03`.
- Oåterkalleligt: inget.
- Test: scenarierna, plus att varje regel som mallen pekar på finns.

## Gränssnitt

Ett fält per rubrik `### <namn på svenska>` med raderna `Kod:`, `Typ:`, `Gäller:` (AB, EF),
`Obligatoriskt:` (ja eller nej), `Ändras över tiden:` (ja eller nej), `Styr:` och
`Fråga:` (så frågar Claude Emil). Fälten:

| Fält | Kod | Värden |
|---|---|---|
| bolagsform | `company_form` | AB, EF |
| organisationsnummer | `organisation_number` | för EF är det ett personnummer |
| räkenskapsårets sista månad | `year_end_month` | 1–12, för EF alltid 12 |
| bokföringsmetod | `accounting_method` | `CASH`, `ACCRUAL` |
| momsperiod | `vat_period` | `MONTH`, `QUARTER`, `YEAR`, `NONE` (inte momsregistrerad) |
| senareläggning av bokföringen | `booking_deferral` | `NONE`, `MONTH`, `QUARTER`, `YEAR` |
| normal nettoomsättning per år | `normal_turnover` | belopp |
| arbetsgivare | `is_employer` | ja, nej |
| preliminärskatt | `has_preliminary_tax` | ja, nej |
| handel inom EU | `eu_trade` | ja, nej |
| momsunderlag över 40 mnkr | `large_taxpayer` | ja, nej |
| bransch | `industry` | text |
| om bolaget | `notes` | fritext som Claude läser som kontext |

- Alla utom bransch och om bolaget är obligatoriska.
- Bolagsform och organisationsnummer ändras inte. Bransch och om bolaget har bara ett
  nuvarande värde. Övriga fält ändras över tiden och gäller från ett datum.
- Räkenskapsåren står inte i mallen, eftersom Fortnox är master för dem (ADR 0009).
  Månaden behövs för år som ännu inte finns i Fortnox.

## Utanför

- Lagring, ändringar och validering av en ifylld profil (`minne/foretagsprofil`).
- Konteringsregler och vanliga leverantörer. De är bokföringsmallar, som går att testa
  och stänga av (`minne/bokforingsmallar`).
