---
id: mcp/arenden
titel: Lägg in, hitta och arbeta vidare med ärenden via Claude
status: klar för bygg
beroenden: [mcp/lasverktyg, minne/arenden]
äger:
  - src/my_accountant/mcp/case_tools.py
  - tests/mcp/test_case_tools.py
kontext: [docs/arkitektur.md, docs/ordlista.md]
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

- `lagg_in_text(text, filnamn)`: sparar råtexten först, så att inget går förlorat om
  uppdelningen misslyckas. Returnerar ett id för texten. `filnamn` anges när texten är
  tolkad ur en fil. Claude läser filen och skickar texten; servern tar inte emot filer.
- `dela_upp(text_id, ärenden)`: Claude skickar sina förslag till ärenden, och
  servern kontrollerar dem mot råtexten enligt `minne/arenden`. Svaret innehåller
  ärendena och det som inte täcktes. Ärendena sparas direkt, utan godkännande, och
  går att rätta i efterhand. Otäckt text visas alltid för Emil.
- Claude söker bland befintliga ärenden före uppdelningen. Gäller ett stycke ett ärende
  som redan finns läggs det till som en anteckning i stället för ett nytt ärende.
- `sok_arenden(fråga, filter)`: högst 10 träffar med nummer, titel, status och
  källstycke. Utan fråga listas öppna och väntande ärenden, senast ändrade först.
- `visa_arende(nummer)`: allt om ärendet, med källtext och historik.
- `uppdatera_arende(nummer, ...)`: anteckning, status, nästa steg, metadata eller
  koppling till en verifikation.
- Vid flera rimliga träffar visar Claude dem och frågar vilken Emil menar.
- Inget verktyg tar tenant-id. En inklistrad text hör till sessionens bolag. Verkar
  ett stycke gälla ett annat bolag säger Claude det i stället för att flytta det.
- Servern anropar ingen egen LLM. Uppdelningen görs av den Claude som Emil pratar med.

## Utanför

- Att ta emot eller spara originalfiler.
- Att bokföra det ett ärende leder till. Det går via `mcp/forslagsverktyg`.
- Att agenten själv utreder öppna ärenden (`agenter/fler-grafer`).
- Påminnelser och en samlad vy över flera bolag.
