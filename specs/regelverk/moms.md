---
id: regelverk/moms
titel: Momsregler som kontextfil med parametrar
status: utkast
beroenden: []
äger:
  - regelverk/moms.md
  - tests/regelverk/test_moms.py
kontext: [regelverk/README.md]
ensam: false
---

# Momsregler

## Mål

`regelverk/moms.md` beskriver momssatser, momsperioder, momskoder och omvänd
skattskyldighet med källa per regel. Satser och perioder är parametrar med
giltighetsdatum, så att en ändrad sats blir data och inte kod.

## Checklista

- Vem: `karna/moms` och agenten vid kontering.
- Startar: läses vid kontering och vid momsperiodens slut.
- Bolagsformer: AB och enskild firma.
- Bokföringsmetod: kontantmetoden påverkar när momsen redovisas.
- Lagregler: mervärdesskattelagen (2023:200) och Skatteverkets vägledning.
- Oåterkalleligt: inget.
- Test: varje sats och periodregel har källa och giltighetsdatum.

## Öppna frågor

1. Vilka momsfall först? A) svensk försäljning och inköp med 25, 12 och 6 %
   (rekommenderas), B) A plus EU-inköp av tjänster med omvänd skattskyldighet,
   C) allt inklusive byggtjänster och export.
2. Momsperiod för dina bolag: månad, kvartal eller år? Det styr vilka regler som
   testas först.
3. Satserna ska kontrolleras mot Skatteverket med datum innan noden blir klar för
   bygg. Att verifiera: tillfälligt sänkt livsmedelsmoms och dess slutdatum.
