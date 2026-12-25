---
id: mcp/blankettkompetens
titel: Resonera fram blankettkompetens med Claude och spara den
status: byggd
beroenden: [data/blankettarkiv, mcp/lasverktyg]
äger:
  - src/my_accountant/mcp/form_knowledge_tools.py
  - tests/mcp/test_form_knowledge_tools.py
kontext: [docs/arkitektur.md, docs/ordlista.md, docs/adr/0011-blankettkompetens-i-databasen.md]
ensam: false
---

# Bygga upp blankettkompetens i samtal

## Mål

Emil och Claude går igenom en blankett fält för fält, gärna med Skatteverkets blankett och
broschyr bifogade i chatten. Claude föreslår vad fältet betyder och hur det räknas ut, Emil
rättar och frågar, och när de är överens sparas definitionen i arkivet.

## Checklista

- Vem: Emil via Claude.
- Startar: Emil vill lägga till en blankett, ett fält eller ett nytt års värden.
- Bolagsformer: AB och enskild firma, enligt blanketten.
- Bokföringsmetod: berörs inte.
- Lagregler: varje definition har en källa som Claude har läst. Är källan osäker eller
  säger två källor olika frågar Claude i stället för att välja.
- Oåterkalleligt: inget. Allt som sparas har en version och kan dras tillbaka.
- Test: scenarierna, plus att text i ett bifogat dokument aldrig startar ett verktyg.

## Gränssnitt

- `visa_kompetens(blankett, period)`: vad som är definierat, luckor och perioder som inte
  är kontrollerade. Utan blankett visas alla blanketter.
- `visa_faltdefinition(nyckel, period)`: definitionen i klartext med källa och historik.
- `foresla_blankett(definition, resonemang)`: blankettens namn, delar och alla fält med
  rubrik. Görs först, så att luckorna syns.
- `foresla_falt(definitioner, resonemang)`: ett eller flera fält. Svaret är kärnans
  prövning, regeln i klartext, räkneexemplet uträknat av kärnan och skillnaden mot den
  version som gäller, samt vilka andra fält som påverkas. Inget används ännu. Beskrivningen
  säger vilket tecken saldon har och hur plus och minus fylls (`karna/blanketter`).
- `foresla_parameter(namn, värde, enhet, giltighet, källa, resonemang)`: till exempel
  statslåneräntan. Svaret visar även fält som påverkas indirekt.
- `spara_kompetens(förslag)`: bara efter att Emil har sett förslaget och sagt ja. Sparar
  exakt det som visades. Flera förslag kan sparas i ett svar. Servern kan inte kontrollera
  Emils ja: det styrs av verktygets beskrivning, och allt går att dra tillbaka.
- `dra_tillbaka(nyckel, version, skäl)` och `exportera_kompetens()`.
- Resonemanget är en kort sammanfattning av vad ni kom fram till och varför, inte chatten.
- Definitioner, resonemang och räkneexempel får inte innehålla uppgifter om ett bolag,
  eftersom arkivet är gemensamt. Claude skriver påhittade tal. Servern avvisar
  organisationsnummer, personnummer och sessionens bolagsnamn med `CONTAINS_COMPANY_DATA`.
  Numren känns igen på kontrollsiffran, med eller utan streck och mellanslag. Namnet känns
  igen när hela namnet står med, oavsett skiftläge.
- Servern anropar ingen egen LLM och tar inte emot filer.

## Ordning att fylla arkivet i

1. INK2 komplett: huvudblankett, räkenskapsschema och skattemässiga justeringar.
2. INK1 tillsammans med NE, för enskild firma.
3. Bilagor när ett bolag behöver dem, till exempel för ränteavdrag.

Det är innehåll som läggs in med verktygen. Ingen blankett är en egen byggnod.

## Utanför

- Att fylla i en blankett för ett bolag (`mcp/blanketter`).
- Att automatiskt hämta nya blanketter från Skatteverket.
