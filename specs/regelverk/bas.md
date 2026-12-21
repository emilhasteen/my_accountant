---
id: regelverk/bas
titel: BAS-kontoplanen som versionerad data
status: utkast
beroenden: []
äger:
  - regelverk/bas/**
  - tests/regelverk/test_bas.py
kontext: [regelverk/README.md]
ensam: true
---

# BAS-kontoplanen som data

## Mål

Kontoplanen finns som maskinläsbar data med version, så att kärnan kan slå upp
konton och agenten kan föreslå dem utan att gissa.

## Checklista

- Vem: `karna/kontoplan` läser datan. Agenten läser kontonamn som kontext.
- Startar: läses vid uppstart och när ett räkenskapsår skapas.
- Bolagsformer: AB och enskild firma (konton i klass 2 skiljer sig).
- Bokföringsmetod: berörs inte.
- Lagregler: BAS är branschpraxis, inte lag.
- Oåterkalleligt: inget.
- Test: varje konto har nummer, namn och klass; inga dubbletter; versionen anges.

## Gränssnitt

- `regelverk/bas/<version>.csv` med kolumnerna `konto;namn;klass` och en
  `regelverk/bas/README.md` som anger källa och version.

## Öppna frågor

1. Vilken BAS-version ska vara först? A) den senaste, B) den som ditt bolag har i
   Fortnox i dag (rekommenderas, då stämmer differentialtestet), C) båda.
2. Får kontoplanen ligga i ett privat repo enligt BAS villkor? Att verifiera hos BAS.
3. Hela kontoplanen eller bara de konton som används i din SIE-historik först?
