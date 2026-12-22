---
id: grund/varvlogg
titel: Orsaken till varje underkänt varv sparas och följer med i PR:en
status: klar för bygg
beroenden: [grund/byggloop]
äger:
  - tools/byggloop/varvlogg.py
  - tools/byggloop/korning.py
  - tools/byggloop/grind.py
  - tools/byggloop/cli.py
  - tests/tools/test_varvlogg.py
kontext: [docs/byggloopen.md, docs/adr/0006-byggloopen.md]
ensam: true
---

# Varvlogg

## Mål

Varje underkänt varv sparar varför det underkändes. När noden är byggd skrivs
orsakerna ut som ett avsnitt till PR-beskrivningen. Körningstillståndet får raderas,
så det är den mergade PR:en som är det bestående minnet av vad som gick fel.

## Checklista

- Vem: `/bygg`, och Emil som läser PR:en.
- Startar: en röd grind i ett byggvarv, `bygg.py varv` efter en underkänd
  granskning, och `bygg.py fas <nod> byggd` innan PR:en öppnas.
- Bolagsformer och bokföringsmetod: berörs inte.
- Lagregler: inga.
- Oåterkalleligt: inget.
- Test: `tests/tools/test_varvlogg.py` binder `varvlogg.feature`. Testerna i
  `test_byggloop.py` ska fortsätta vara gröna. Invariant: varje varv som räknas
  har exakt en rad i loggen.

## Gränssnitt

- Tabellen `varvlogg` i `.bygg/körning.db`: nod, varv, fas, källa (`grind` eller
  `granskning`), orsak, tid. Den skapas även i en databas som redan finns.
- En röd grind i ett byggvarv sparar namnen på de röda stegen och första felraden
  per steg. Det sker i koden, utan att någon agent behöver komma ihåg det.
- `bygg.py varv <nod> --orsak "<text>"`: orsaken är obligatorisk. Utan den räknas
  inget varv, och felet visar hur kommandot ska skrivas.
- `bygg.py varvlogg <nod>` skriver avsnittet `## Underkända varv` i Markdown, en
  punkt per varv. Finns inga underkända varv skrivs ingenting.
- `bygg.py fas <nod> byggd` skriver samma avsnitt och säger att det ska med i
  PR-beskrivningen.
- En orsak kortas till 300 tecken.
- `slapp` och en ny reservation behåller raderna, så att även ett avbrutet försök
  syns i nästa PR för noden.
- Bara Pythons standardbibliotek och Python 3.9-kompatibel kod (ADR 0006).

## Utanför

- Att läsa orsakerna över flera PR:er och föreslå förbättringar av byggloopen.
- Hela grindloggen. Den ligger kvar i `.bygg/grind.log`.
