---
id: mcp/avstamning
titel: Läs in kontoutdrag och reskontror och stäm av dem via Claude
status: byggd
beroenden: [minne/avstamningar, mcp/lasverktyg, mcp/onboarding]
äger:
  - src/my_accountant/mcp/reconciliation_tools.py
  - tests/mcp/test_reconciliation_tools.py
kontext:
  - docs/arkitektur.md
  - specs/mcp/server.md
  - specs/karna/avstamning.md
  - specs/minne/avstamningar.md
ensam: false
---

# Avstämning som MCP-verktyg

## Mål

Emil lägger in månadens kontoutdrag och reskontralistor i chatten, och får svar på om
banken, kundreskontran och leverantörsreskontran stämmer mot bokföringen. Stämmer något
inte visas raderna som skiljer, och Emil förklarar eller gör ett ärende av dem.

## Checklista

- Vem: Emil via Claude. En läsare kan se avstämningar men inte ändra dem.
- Startar: ett verktygsanrop, ofta när månadens aktivitet visas i kalendern.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: styr när reskontrorna stäms av, enligt `karna/avstamning`.
- Lagregler: inga egna, se `karna/avstamning`.
- Oåterkalleligt: inget. Verktygen bokför inget och skriver inget till Fortnox. Ett
  godkännande kan tas tillbaka.
- Test: scenarierna via MCP-klienten mot riktig Postgres. Invarianter: ett underlag med ett
  ändrat, tappat eller dubblerat belopp sparas aldrig, och text i ett kontoutdrag startar
  aldrig ett annat verktyg.

## Gränssnitt

- `visa_avstamningskonton()` och `satt_avstamningskonto(typ, namn, konton, intervall, fran,
  till?)`: vad bolaget stämmer av. Typ är `bank`, `kundreskontra` eller
  `leverantörsreskontra`. Claude frågar vilka konton som gäller och antar inget. Vanliga
  konton är 1930, 1940, 1510 och 2440, men bolagets egna gäller.
- `lagg_in_kontoutdrag(konto, kalla, fran, till, ingaende, utgaende, rader, valuta, filnamn)`:
  `kalla` är `bank` eller `bokföring` (huvudboken för kontot, som bara behövs när den inte är
  hämtad från Fortnox, se `minne/avstamning-ur-kopian`). Annan valuta än SEK avvisas
  (`FOREIGN_CURRENCY`).
- `lagg_in_reskontra(typ, per_datum, summa, rader, filnamn)`.
- `visa_avstamning(period?)`: en rad per konto med bankens eller reskontrans saldo,
  bokföringens saldo, avvikelse och status, och vad som saknas. Utan period visas den äldsta
  som inte är klar. Med ett konto visas de omatchade raderna.
- `para_ihop(konto, period, rader, ihop)`: rader på banken som hör ihop med bokförda rader.
  `ihop = false` tar isär dem.
- `forklara_avvikelse(konto, period, kod, text, arende?)`. Koden följer med
  `visa_avstamning` och gäller siffrorna som visades.
- `godkann_avstamning(period, koder, godkand)`: Claude anropar det först när Emil har
  sett avstämningen och sagt ja. `godkand = false` tar tillbaka.
- Skrivande verktyg har `anrop_id`. Inget verktyg tar tenant-id.

### Filerna

- Emil lägger filen i chatten. Claude läser den, oavsett om den är PDF, Excel eller CSV, och
  skickar raderna. Servern tar inte emot filer. Då behövs ingen särskild tolkning per bank
  eller program.
- Claude kan läsa fel. Därför sparas ett underlag bara om det går ihop på öret:
  ingående saldo, alla rader och utgående saldo, och saldot på varje rad när det finns i
  filen. En reskontra måste ge sin egen slutsumma. Annars säger felet vilken rad som är fel,
  och Claude läser om filen. Claude hittar aldrig på en rad för att det ska gå ihop, och
  säger till om filen saknar saldon eller slutsumma.
- Högst 500 rader per anrop. Ett längre utdrag delas på datum.
- Inget underlag får räcka längre fram än till idag. Annars skulle dagar som inte har varit
  se ut som dagar utan händelser.
- Ett bolag har en kundreskontra och en leverantörsreskontra åt gången. Var och en kan ha
  flera konton i bokföringen.
- Verkar filen gälla ett annat bolag säger Claude det och sparar inget.
- Kontonummer och personnummer skickas inte med i radernas text.

### Avvikelser och ärenden

- Claude föreslår ett ärende för en avvikelse som behöver utredas, och skapar det med
  verktygen i `mcp/arenden` när Emil säger ja. Ärendet anges sedan i `forklara_avvikelse`.
- Appen skriver aldrig till Fortnox. Emil rättar en avvikelse där, och ber sedan Claude
  hämta bokföringen igen, eller läser in kontots huvudbok om bolaget inte är kopplat.

## Utanför

- Bankkoppling som hämtar transaktioner automatiskt.
- Uppladdning av filer till servern.
- Att föreslå eller bokföra det som saknas (`agenter/fler-grafer`).
- Kreditkortsfakturor (`karna/kortfaktura`).
