---
id: minne/avstamning-ur-kopian
titel: Avstämningen använder bokföringen som är hämtad från Fortnox
status: byggd
beroenden: [fortnox/hamtning, minne/avstamningar, mcp/avstamning, mcp/avstamning-i-kalendern]
äger:
  - src/my_accountant/memory/reconciliations.py
  - src/my_accountant/mcp/reconciliation_tools.py
  - tests/memory/test_reconciliations_from_copy.py
  - tests/mcp/test_reconciliation_from_copy.py
kontext:
  - specs/fortnox/hamtning.md
  - specs/minne/avstamningar.md
  - specs/mcp/avstamning.md
  - docs/adr/0009-fortnox-ar-master.md
ensam: false
---

# Avstämningen ur kopian av Fortnox

## Mål

Är bokföringen hämtad från Fortnox räcker det att Emil lägger in bankens kontoutdrag eller
reskontran. Bokföringens sida läses ur kopian, med ingående balans, så att saldot på till
exempel 1930 blir det som står i Fortnox. Huvudboken behövs inte som egen fil.

## Checklista

- Vem: Emil via Claude, samma verktyg som förut.
- Startar: en avstämning visas. Den hämtar aldrig själv från Fortnox.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: påverkar inget här. Kopian läses på samma sätt.
- Lagregler: den ingående balansen är förra årets utgående (ÅRL 2 kap. 4 § första stycket 7
  för den som omfattas av årsredovisningslagen).
- Oåterkalleligt: inget. Ingen migrering, och inget skrivs i kopian eller till Fortnox.
- Test: scenarierna mot riktig Postgres. Invarianter: kopian och samma huvudbok inläst som
  fil ger samma saldon och avvikelse, och ett annat bolags kopia påverkar aldrig svaret.

## Gränssnitt

### Bokföringens sida

- För varje konto läses de räkenskapsår som är hämtade i sin helhet. Kopian gäller från årets
  första dag till och med dagen för hämtningen, dock längst till årets sista dag. Dagar efter
  hämtningen är okända och visas som saknade, aldrig som dagar utan händelser.
- En rad i kopian får verifikationens nummer först i texten, som "A12 Hyra januari", så att
  den går att hitta i Fortnox. Rader på noll kronor är inte med.
- Kopian gäller före en inläst huvudbok för samma dagar. En inläst huvudbok används bara för
  dagar som kopian inte täcker, till exempel för ett bolag som inte är kopplat till Fortnox.
- En huvudbok där kopian redan täcker alla dagar sparas inte. Felet är `ALREADY_FETCHED`,
  och säger när hämtningen gjordes.
- En ny hämtning räknas in direkt. Ändrar den siffrorna för en godkänd månad blir statusen
  `CHANGED`, och aktiviteten i kalendern öppnas igen.

### Ingående balans

Den första som finns gäller:

1. Årets ingående balans i Fortnox.
2. Året före slutar dagen innan: dess ingående balans plus årets alla rader. Så är det ofta
   i januari, innan det förra året är avslutat.
3. Året är det första i Fortnox: noll, eftersom huvudboken i Fortnox då också börjar på noll.
   Saknas en ingående balans på riktigt syns det som en avvikelse mot banken.

Annars täcker kopian inte året. Svaret säger när balansen kommer från 2 eller 3.

### I svaret

- `AccountReconciliation.book_source`: `BookSource` med `fetched_at` och `opening`
  (`OpeningSource`: `FORTNOX`, `PREVIOUS_YEAR` eller `FIRST_YEAR`), för räkenskapsåret som
  periodens sista dag hör till. `None` om kopian inte täcker någon dag i perioden det året.
  Har året före självt räknats från noll är det fortfarande `FIRST_YEAR`.
- `visa_avstamning` visar `bokforingen_hamtad`, och `ingaende_balans` i ord när den inte
  kommer från Fortnox.
- Saknas bokföring föreslår Claude `hamta_fran_fortnox`, och ber om huvudboken som fil bara
  om bolaget inte är kopplat. Efter en rättelse i Fortnox räcker det att hämta igen.

## Utanför

- Reskontrorna från Fortnox. De läses från fil så länge.
- Balanskontonas saldo i `visa_saldo` (`mcp/lasverktyg`).
- Att starta en hämtning automatiskt.
