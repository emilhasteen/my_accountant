---
id: karna/kalender
titel: Beräkning av återkommande aktiviteter per bolag
status: utkast
beroenden: [regelverk/frister, karna/perioder, karna/regelmotor]
äger:
  - src/my_accountant/ledger/calendar.py
  - tests/ledger/test_calendar.py
kontext: [regelverk/README.md, docs/ordlista.md]
ensam: false
---

# Aktivitetskalendern i kärnan

## Mål

Kärnan räknar fram vilka återkommande aktiviteter ett bolag har i ett datumintervall
och när var och en senast ska vara gjord. Beräkningen är ren kod utan I/O: samma
bolagsuppgifter och regelpaket ger alltid samma kalender. Ingen LLM räknar datum.

## Checklista

- Vem: `mcp/kalender`, senare agentgraferna.
- Startar: ett anrop med bolagets uppgifter och ett intervall.
- Bolagsformer: AB och enskild firma, med olika aktiviteter. AB kan ha brutet räkenskapsår.
- Bokföringsmetod: påverkar inte vilka aktiviteter som finns.
- Lagregler: `regelverk/frister.md`.
- Oåterkalleligt: inget.
- Test: scenarierna plus invarianter: inget skattedatum infaller på en lördag,
  söndag eller helgdag, varje period får exakt en aktivitet per skyldighet, och två
  angränsande intervall ger tillsammans samma resultat som hela intervallet.

## Gränssnitt

- `ObligationProfile`: `company_form`, `financial_years`, `vat_period`
  (`MONTH`, `QUARTER`, `YEAR` eller ingen), `is_employer`, `has_preliminary_tax`,
  `eu_trade`, `large_taxpayer` (över 40 mnkr).
- `CalendarActivity`: `kind`, `period`, `due_date`, `rule_id`. `kind` och `period`
  identifierar aktiviteten och är stabila när datumet räknas om.
- `activities(profile, rules, start, end) -> list[CalendarActivity]`, sorterad på
  `due_date`.
- Saknas en uppgift som behövs blir det felet `INCOMPLETE_PROFILE` med fältets namn,
  aldrig ett gissat datum.
- Fristernas parametrar läses ur regelpaketet via `karna/regelmotor`.
- Helgdagar räknas på samma sätt som `karna/regelmotor` räknar "arbetsdag".

## Utanför

- Var bolagets uppgifter lagras (`minne/foretagsprofil`).
- Status och visning (`mcp/kalender`).
- Belopp att betala. Kalendern anger bara datum.
- Löpande bokföringsfrister per affärshändelse (`karna/regelmotor`).

## Öppna frågor

1. Ska ett bolag kunna ha egna återkommande aktiviteter, till exempel "skicka
   underlag till revisorn"? A) nej, bara regelstyrda i första versionen
   (rekommenderas), B) ja, med namn, startdatum och intervall per bolag.
