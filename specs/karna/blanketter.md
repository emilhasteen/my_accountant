---
id: karna/blanketter
titel: Räkna fram en ifylld blankett ur bokföringen
status: utkast
beroenden: [regelverk/ink2, karna/kontoplan, karna/regelmotor, karna/perioder]
äger:
  - src/my_accountant/forms/**
  - tests/forms/**
kontext: [regelverk/README.md, specs/regelverk/blanketter.md, docs/ordlista.md]
ensam: false
---

# Blankettberäkningen i kärnan

## Mål

Kärnan fyller i en blankett ur bokföringens saldon, arkivets regler och Emils svar, och
visar för varje fält hur beloppet kom till. Beräkningen är ren kod utan I/O: samma indata
ger alltid samma blankett. Ingen LLM räknar.

## Checklista

- Vem: `mcp/blanketter`, senare årsbokslutsgrafen.
- Startar: ett anrop med räkenskapsår, saldon, svar och regelpaket.
- Bolagsformer: AB med INK2. Andra blanketter följer arkivet.
- Bokföringsmetod: kontantmetodens uppbokning vid årets slut ska vara gjord först.
- Lagregler: källan följer med varje fält ur arkivet.
- Oåterkalleligt: inget. Inget bokförs och inget lämnas in.
- Test: scenarierna plus invarianter: tillgångar är lika med eget kapital och skulder på
  INK2R när bokföringen balanserar, högst ett av 4.15 och 4.16 är ifyllt, och varje ifyllt
  fält har ett spår till konton, fält, parametrar eller ett svar.

## Gränssnitt

- `FieldKey(form, field)`: `parse("INK2 1.6 a")` och `str` ger `ink2 1.6a`.
- `TaxPeriod`: `2025P4`, räknas fram ur räkenskapsårets sista dag.
- `fill(form, year, balances, answers, previous, rules) -> FilledForm`. `previous` är
  förra årets ifyllda blankett, om den finns.
- `FilledField`: `key`, `plus`, `minus` (`Money` eller kWh), `status` och `trace`.
- `status`: `COMPUTED` (uträknat), `ANSWERED` (Emils svar), `PREPRINTED` (ska jämföras med
  Skatteverkets förtryckta uppgift), `EMPTY` (gäller inte) och `NEEDS_ANSWER`.
- `trace`: konton med saldon, andra fält, parametrar med version, svar och källa.
- Fält med `NEEDS_ANSWER` räknas aldrig som noll i tysthet. Fält som bygger på dem får
  också `NEEDS_ANSWER`, och listan över det som saknas följer med blanketten.
- Ett fält eller en period som inte finns i arkivet ger arkivets fel, till exempel
  `NOT_VERIFIED`.

## Utanför

- Var svaren sparas (`mcp/blanketter`).
- SRU-filen och inlämningen till Skatteverket.
- Beräkning av själva skatten och bokföring av den.
- Skatteplanering, som hur mycket som ska sättas av till periodiseringsfond.

## Öppna frågor

1. Hur avrundas belopp till hela kronor? A) öretalen faller bort i varje fält och summor
   räknas ur de avrundade fälten, så att blanketten går ihop (rekommenderas), B) summor
   räknas ur öresbeloppen. Att verifiera: SKV 294 säger bara "hela kronor" och att
   avrundningsfel ska bortses från.
