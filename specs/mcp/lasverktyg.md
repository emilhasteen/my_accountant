---
id: mcp/lasverktyg
titel: MCP-läsverktyg för saldon och verifikationer
status: byggd
beroenden: [mcp/server, mcp/arenden, data/schema]
äger:
  - src/my_accountant/mcp/read_tools.py
  - tests/mcp/test_read_tools.py
kontext:
  - docs/adr/0009-fortnox-ar-master.md
  - docs/adr/0015-appen-ar-aldrig-master.md
  - specs/mcp/server.md
  - specs/data/schema.md
ensam: false
---

# MCP-läsverktyg

## Mål

Emil kan fråga Claude om bokföringen i ett bolag där han har en roll: vad som är bokfört
på ett konto, och vilka verifikationer som finns. Svaren kommer ur kopian av Fortnox och
räknas av kod. Det syns alltid hur färska uppgifterna är och vad som inte är med.

## Checklista

- Vem: Emil, eller en läsare som en revisor, via Claude.
- Startar: ett verktygsanrop när någon frågar om bokföringen.
- Bolagsformer: AB och enskild firma, även brutet, förkortat och förlängt räkenskapsår.
- Bokföringsmetod: berörs inte. Svaret är det som är bokfört, oavsett metod.
- Lagregler: inga egna. Fortnox är master för räkenskaperna (ADR 0009 och 0015).
- Oåterkalleligt: inget. Verktygen läser bara.
- Test: scenarierna via MCP-klienten mot appen. Invarianter: beloppet för ett kontointervall
  är summan av beloppen för kontona i det, och summan av alla konton är noll. En
  verifikation på väg till Fortnox ändrar aldrig ett belopp.
- Filer: bara nodens två egna. Servern hittar verktygsfilen själv.

## Gränssnitt

### Gemensamt för verktygen

- Endpoints under `/api/bokforing`. Verktygen anropar dem med `call_api` och är märkta som
  läsande. Inget verktyg tar tenant som parameter.
- Konton, belopp, verifikationsnummer och räkenskapsår skrivs som i ärendeverktygen, så
  att ett svar från det ena kan användas i det andra. Typerna återanvänds därifrån.
- `rakenskapsar` är kalenderåret då räkenskapsåret slutar: 2025/26 är `2026`. Slutar två
  räkenskapsår samma kalenderår blir felet `AMBIGUOUS_YEAR` med slutdagarna, och då anges
  slutdagen i stället: `2026-04-30`. Då anger även svaren slutdagen.
  Finns året inte blir felet `UNKNOWN_YEAR` med de år som finns.
- Utan `rakenskapsar` gäller det senaste räkenskapsåret som har börjat, i svensk tid.
  Sökningen gäller då alla år. Varje svar säger vilket räkenskapsår det gäller, sökningen
  `alla` när inget är valt.
- Varje svar har `hamtat`: när kopian senast hämtades från Fortnox, i svensk tid. Har inget
  hämtats blir felet `NOT_FETCHED`, aldrig ett svar med noll eller en tom lista.
- Godkända verifikationer som ännu inte är hämtade från Fortnox ligger för sig i
  `pa_vag_till_fortnox`. De ingår aldrig i ett belopp eller bland träffarna.

### Verktygen

- `visa_saldo(konton, rakenskapsar?, till_och_med?)`: högst 20 konton eller intervall, som
  `1930` och `5000-5999`. Per post: `debet`, `kredit`, belopp (debet minus kredit), antal
  verifikationer och vad som är på väg till Fortnox.
  - Resultatkonton (klass 3–8): beloppet heter `saldo`.
  - Balanskonton (klass 1–2): kopian saknar ingående balanser. Beloppet heter därför
    `forandring`, och posten har `ingaende_balans: "saknas"`. Claude får inte kalla det saldo.
  - Ett intervall med både balans- och resultatkonton ger felet `MIXED_ACCOUNTS`.
  - Ett konto utan rader till och med dagen får `"0,00"` och noll verifikationer.
    Beskrivningen säger att kontonumret då kan vara fel.
  - `till_och_med` begränsar även det som är på väg till Fortnox. En dag utanför
    räkenskapsåret ger felet `DATE_OUTSIDE_YEAR`.
- `sok_verifikationer(text?, konto?, belopp?, fran?, till?, rakenskapsar?)`: allt som anges
  ska stämma, och minst en uppgift krävs. `text` söker varje ord i beskrivningen och
  radernas text utan skillnad på stora och små bokstäver. `belopp` är exakt debet eller
  kredit på en rad, och `0,00` bara en rad som är noll på båda sidor. Är
  `konto` också angivet ska samma rad stämma. Senaste bokföringsdagen först, högst 20
  träffar, med `antal` för alla. Samma villkor gäller det som är på väg.
- `visa_verifikation(nummer, rakenskapsar?)`: bokföringsdag, beskrivning och alla rader.
  Har den försvunnit ur Fortnox säger felet `REMOVED_IN_FORTNOX` det. Har den aldrig funnits
  blir det 404.

### Det som Claude får veta i verktygens beskrivningar

- Räkna aldrig ihop belopp själv: fråga efter ett intervall.
- Verktygen vet inte om ett underlag är bifogat. Svaret har fältet
  `underlag: "kontrollera i Fortnox"` på en visad verifikation, så att Claude aldrig säger
  att underlaget finns eller saknas.
- Ärenden om en verifikation finns med `sok_arenden`.

## Utanför

- Balans- och resultaträkning. De kräver ingående balanser och kontonas namn, och blir en
  egen nod efter `fortnox/hamtning` och `karna/kontoplan`.
- Ingående balanser i kopian (`fortnox/hamtning`). När de finns ändras den här noden så att
  även balanskonton får `saldo`.
- Att hämta från Fortnox på begäran (`fortnox/hamtning`), och att visa eller bifoga
  underlag (`fortnox/underlag`).
- Förslag och godkännande (`mcp/forslagsverktyg`).
- Frågor över flera bolag i ett anrop: varje anslutning gäller ett bolag.
