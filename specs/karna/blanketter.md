---
id: karna/blanketter
titel: Räkna fram en ifylld blankett ur bokföringen
status: byggd
beroenden: [karna/blankettregler]
äger:
  - src/my_accountant/forms/fill.py
  - tests/forms/test_fill.py
kontext: [specs/karna/blankettregler.md, docs/ordlista.md]
ensam: false
---

# Blankettberäkningen i kärnan

## Mål

Kärnan fyller i en blankett ur bokföringens saldon, arkivets regler och Emils svar, och
visar för varje fält hur beloppet kom till. Beräkningen är ren kod utan I/O: samma indata
ger alltid samma blankett. Ingen LLM räknar.

## Checklista

- Vem: `mcp/blanketter`, senare årsbokslutsgrafen.
- Startar: ett anrop med räkenskapsår, saldon, svar och arkiv.
- Bolagsformer: de som arkivets blanketter gäller. Noden testas med INK2.
- Bokföringsmetod: kontantmetodens uppbokning vid årets slut ska vara gjord först.
- Lagregler: källan följer med varje fält ur arkivet.
- Oåterkalleligt: inget. Inget bokförs och inget lämnas in.
- Test: scenarierna plus invarianter: tillgångar är lika med eget kapital och skulder på
  INK2R, så när som på avrundningen, när bokföringen balanserar, högst ett av 4.15 och
  4.16 är ifyllt, och varje ifyllt fält har ett spår till konton, fält, parametrar eller
  ett svar.

## Gränssnitt

- `fill(form, year, balances, answers, previous, archive) -> FilledForm`. `balances` är
  ingående och utgående saldon per konto, debet minus kredit, så skulder och intäkter är
  negativa. `previous` är förra årets ifyllda blankett och andra blanketter för samma år,
  till exempel NE när INK1 fylls i. Säger två blanketter olika väljs ingen av dem.
- Bolagsformen prövas inte här. Det gör `mcp/blanketter`.
- `FilledForm`: fälten, versionen av varje definition och listan över det som saknas.
- `FilledField`: `key`, `plus`, `minus` (`Money` eller kWh), `status` och `trace`.
- `status`: `COMPUTED` (uträknat), `ANSWERED` (Emils svar), `PREPRINTED` (ska jämföras med
  Skatteverkets förtryckta uppgift), `EMPTY` (gäller inte), `NEEDS_ANSWER`
  (Emil ska bedöma) och `NOT_DEFINED` (kompetensen saknas i arkivet).
- Ett belopp hamnar i plus eller minus efter sitt tecken. Är regelns yttersta steg
  `Difference(a, b)` fylls båda: `a` i plus och `b` i minus. Ett netto skrivs
  `Sum(Difference(a, b))`. Ett fält utan ruta i arkivet är `NOT_DEFINED`.
- `EMPTY` är ett fält med regel som räknats till noll. Ett förtryckt fält är `PREPRINTED`
  även vid noll, eftersom det ändå ska jämföras.
- Ett fält utan regel besvaras under sin nyckel. Förra årets fält kan också besvaras, som
  "förra årets ink2 4.16". Ett svar ersätter aldrig en uträkning.
- Fälten räknas i den ordning de beror på varandra, oavsett ordningen på blanketten.
- `trace`: konton med saldon, andra fält, parametrar med version, svar och källa.
- Fält med `NEEDS_ANSWER` eller `NOT_DEFINED` räknas aldrig som noll i tysthet. Fält som
  bygger på dem får samma status.
- Ett konto med saldo som inget fält på balans- eller resultaträkningen tar med ger
  `UNMAPPED_ACCOUNT`, och ett konto som två av de fälten tar med ger
  `ACCOUNT_USED_TWICE`. Övriga fält, som 4.20, får läsa samma konton igen. Ingående saldo
  räknas inte som medtaget, och årets förändring bara på resultatkonton.
- En period som inte är kontrollerad ger arkivets fel `NOT_VERIFIED`.
- INK2R balanserar på öret i bokföringen men kan skilja några kronor efter avrundningen.
  Skillnaden redovisas och döljs aldrig (SKV 294: bortse från avrundningsfel). Den står i
  `balance_difference`, som är tom när ett värde saknas eller ett odefinierat fält kan
  dölja ett balanskonto.

## Utanför

- Var svaren sparas (`mcp/blanketter`).
- SRU-filen och inlämningen till Skatteverket.
- Beräkning av själva skatten och bokföring av den.
- Skatteplanering, som hur mycket som ska sättas av till periodiseringsfond.
