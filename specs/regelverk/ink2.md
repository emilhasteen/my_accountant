---
id: regelverk/ink2
titel: INK2 räkenskapsschema och skattemässiga justeringar i arkivet
status: utkast
beroenden: [regelverk/blanketter, regelverk/bas]
äger:
  - regelverk/blanketter/ink2/2-balansrakning.toml
  - regelverk/blanketter/ink2/3-resultatrakning.toml
  - regelverk/blanketter/ink2/4-justeringar.toml
  - tests/regelverk/test_ink2.py
kontext: [regelverk/README.md, specs/regelverk/blanketter.md]
ensam: false
---

# INK2R och INK2S i kompetensarkivet

## Mål

Alla fält på räkenskapsschemat (2.1 till 2.50 och 3.1 till 3.27) och på skattemässiga
justeringar (4.1 till 4.22 och de två upplysningarna om årsredovisningen) finns i arkivet
med källa, ursprung och koppling till konton. Därmed är INK2 komplett.

## Checklista

- Vem: `karna/blanketter` och `mcp/blanketter`.
- Startar: läses när INK2 fylls i.
- Bolagsformer: AB.
- Bokföringsmetod: berörs inte; fälten läser det färdiga bokslutet.
- Lagregler: inkomstskattelagen (1999:1229), till exempel 30 kap. 6 a § för schablonintäkt
  på periodiseringsfonder. SKV 294 för anvisningarna.
- Oåterkalleligt: inget.
- Test: scenarierna plus invarianter: varje balans- och resultatkonto i kontoplanen hör
  till exakt ett fält på INK2R, eller står i en lista över undantag med motivering.

## Det som avgör fälten

- 2.1 till 2.50 och de flesta fält i 3 har ursprung `konton`.
- 3.26 eller 3.27 fylls i, aldrig båda. De förs till 4.1 och 4.2.
- 4.15 förs till 1.1. Summan av 4.14c och 4.16 förs till 1.2.
- 4.3a hämtas från 3.25. 4.6a, 4.6b och 4.6d är beräkningar med parametrar.
- 4.3b, 4.3c, 4.5b, 4.5c, 4.13 och 4.14b till 4.14c är bedömningar med ursprung `svar`.
  Kontot ger ett förslag, men Emil avgör.
- 4.14a är förra årets punkt 1.2. Den hämtas från förra årets blankett eller besvaras.
- Koncernbidrag redovisas olika: i resultaträkningen (3.19 och 3.20) enligt K2, annars
  kanske mot eget kapital (4.4a och 4.6c). Samma bidrag får aldrig tas upp på båda ställena.

## Utanför

- Bilagorna N3B, N4, N7, N8, N9 och N12.
- INK4 och NE.

## Öppna frågor

1. Kopplingen mellan konton och fält finns i ett kopplingsschema hos BAS. Får det ligga
   i ett privat repo? Samma fråga som i `regelverk/bas`. Att verifiera hos BAS.
2. Fältkoderna (`sru`) finns i Skatteverkets fältnamnstabell, som behöver laddas ner och
   läggas i projektet. A) hämta den för 2025P4 och 2026P4 nu, B) vänta till noden som
   skapar SRU-filen (rekommenderas).
