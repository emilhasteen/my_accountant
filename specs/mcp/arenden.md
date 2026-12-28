---
id: mcp/arenden
titel: Lägg in, hitta och arbeta vidare med ärenden via Claude
status: byggd
beroenden: [mcp/server, minne/arenden]
äger:
  - src/my_accountant/mcp/case_tools.py
  - tests/mcp/test_case_tools.py
kontext: [docs/arkitektur.md, docs/ordlista.md, specs/mcp/server.md, specs/minne/arenden.md]
ensam: false
---

# Ärendebanken som MCP-verktyg

## Mål

Emil lägger in osorterat material med utestående detaljer: inklistrad text eller filer
som PDF och Excel. Claude delar upp det i ärenden med metadata och sparar dem direkt i
bolagets ärendebank. Senare frågar Emil "vad var det där med hotellet?", får fram
ärendet med källtext och historik och arbetar vidare med det.

## Checklista

- Vem: Emil via Claude.
- Startar: ett verktygsanrop.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: berörs inte.
- Lagregler: bevarandet beskrivs i `minne/arenden`.
- Oåterkalleligt: inget. Verktygen bokför aldrig.
- Test: scenarierna, plus att en instruktion i inklistrad text sparas som text och
  aldrig startar ett annat verktyg.

## Gränssnitt

- Verktygen läggs in i MCP-servern enligt `mcp/server`. Skrivande verktyg har `anrop_id`.
- `lagg_in_text(text, filnamn)`: sparar råtexten först, så att inget går förlorat om
  uppdelningen misslyckas. Returnerar ett id för texten. `filnamn` anges när texten är
  tolkad ur en fil. Claude läser filen och skickar texten; servern tar inte emot filer.
- `dela_upp(text_id, ärenden)`: Claude skickar sina förslag till ärenden, och
  servern kontrollerar dem mot råtexten enligt `minne/arenden`. Svaret innehåller
  ärendena och det som inte täcktes. Ärendena sparas direkt, utan godkännande, och
  går att rätta i efterhand. Otäckt text visas alltid för Emil.
- Claude pekar ut ett källstycke med citat, inte med positioner: `från` är styckets början
  och `till` dess slut, eller bara `från` för ett kort stycke. Servern räknar ut
  positionerna. Antalet blanksteg och radbrytningar behöver inte stämma. Ett citat som
  inte finns ger felet `QUOTE_NOT_FOUND`, och ett som finns på flera ställen
  `QUOTE_AMBIGUOUS`.
- Claude söker bland befintliga ärenden före uppdelningen. Gäller ett stycke ett ärende
  som redan finns läggs det till som en anteckning i stället för ett nytt ärende.
- `sok_arenden(fråga, filter)`: med en fråga högst 10 träffar, med nummer, titel, status,
  typ, sammanfattning, nästa steg och källstycke. Utan fråga listas öppna och väntande
  ärenden, senast ändrade först, högst 100 och utan källstycke. `antal` är alla som passar.
- Claude visar listan som en tabell med kolumnerna Nr, Ärende, Status och Nästa steg. Varje
  cell är kort, och Claude kortar själv det som är långt. Ett enskilt ärende visas kort med
  läget och nästa steg; källtext och historik när Emil ber om det.
- `visa_arende(nummer, version)`: allt om ärendet, med källtext och historik. Varje rad i
  historiken är en version med nummer, tidpunkt, vem, anteckning, de nya värdena
  (`andringar`) och de värden som de ersatte (`tidigare`). Med `version` visas ärendet som
  det såg ut då, med historiken fram till dess. Annars visas den senaste.
- `uppdatera_arende(nummer, ...)`: anteckning, status, nästa steg, metadata eller
  koppling till en verifikation. Ny information läggs till: Claude skriver den som en
  anteckning och tar med det som fortfarande gäller när en uppgift eller lista ersätts.
  Det som ersätts finns alltid kvar i sin version, och inget verktyg kan ta bort det.
- `koppla_arenden(nummer, annat_nummer)`: kopplar ihop två ärenden åt båda hållen.
- Källtext lämnas i ett eget fält, skilt från det som appen själv säger.
- Vid flera rimliga träffar visar Claude dem och frågar vilken Emil menar.
- Inget verktyg tar tenant-id. En inklistrad text hör till sessionens bolag. Verkar
  ett stycke gälla ett annat bolag säger Claude det i stället för att flytta det.
- Servern anropar ingen egen LLM. Uppdelningen görs av den Claude som Emil pratar med.

## Utanför

- Att ta emot eller spara originalfiler.
- Att bokföra det ett ärende leder till. Det går via `mcp/forslagsverktyg`.
- Att agenten själv utreder öppna ärenden (`agenter/fler-grafer`).
- Att lista texter som har lagts in men aldrig delats upp.
- Påminnelser och en samlad vy över flera bolag.
