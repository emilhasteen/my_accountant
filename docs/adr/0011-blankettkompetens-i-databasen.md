# 0011: Blankettkompetens växer fram i samtal och sparas i databasen

Status: föreslagen
Kompletterar: 0004

## Sammanhang

Enligt [ADR 0004](0004-regelverk-som-versionerad-data.md) ligger regelverket som filer i
repot, och en ändring är en PR. Hur en deklarationsblankett fylls i är kompetens som Emil
bygger upp fält för fält tillsammans med Claude, medan appen används. En PR per fält gör
det för långsamt, och nya blanketter och bilagor ska inte kräva ny kod.

## Beslut

1. Definitioner av blanketter, fält och deras skatteparametrar sparas i databasen, inte
   i `regelverk/`. Övriga lagregler följer ADR 0004.
2. Claude resonerar fram definitionen med Emil. Den sparas först när Emil har sett
   den färdiga definitionen och sagt ja.
3. En beräkningsregel är data som kärnan räknar ut, uppbyggd av ett fast antal byggstenar.
   Den är aldrig kod eller fritext som en LLM tolkar vid ifyllandet.
4. Kärnan prövar varje definition före sparandet: källa finns, referenser stämmer och
   minst ett räkneexempel ger rätt svar.
5. Arkivet är gemensamt för alla bolag och innehåller aldrig uppgifter om ett bolag. Det
   ligger i databasschemat `kompetens`, skilt från tabellerna med `tenant_id` och RLS.
6. Versioner läggs bara till. En ifylld blankett anger vilka versioner den bygger på.

## Konsekvenser

- Git är inte längre säkerhetskopian för den här kunskapen. Arkivet går därför att
  exportera till en fil och läsa in igen.
- Räkneexemplen gör samma jobb som Gherkin-scenarierna gör för reglerna i repot.
- Ett bolags egna bedömningar är svar per räkenskapsår och ligger bakom RLS.
