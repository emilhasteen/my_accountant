---
id: regelverk/bokforingslagen
titel: Bokföringslagen och BFNAR 2013:2 som kontextfil med scenarier
status: klar för bygg
beroenden: []
äger:
  - regelverk/bokforingslagen.md
  - tests/regelverk/test_bokforingslagen.py
kontext: [regelverk/README.md, docs/adr/0004-regelverk-som-versionerad-data.md]
ensam: false
---

# Bokföringslagen som kontextfil

## Mål

`regelverk/bokforingslagen.md` beskriver på svenska de regler i BFL och BFNAR 2013:2
som tabellen i `regelverk/README.md` listar, med källa per regel och regelparametrar
som data. Varje regel har ett scenario i `bokforingslagen.feature`.

## Checklista

- Vem: byggaren och kärnans tester läser filen. Emil och en revisor ska kunna läsa den.
- Startar: läses när en nod har den i `kontext`.
- Bolagsformer: AB och enskild firma. Skillnader anges per regel.
- Bokföringsmetod: kontant- och faktureringsmetod. Skillnader anges per regel.
- Lagregler: BFL 5 kap. 2, 5, 7 och 11 §§, 6 kap. 1 och 3 §§, 7 kap. 2 §;
  BFNAR 2013:2 p. 3.1–3.3 och 3.6–3.8.
- Oåterkalleligt: inget.
- Test: `tests/regelverk/test_bokforingslagen.py` kontrollerar att varje regel har en
  källa och ett scenario som citerar samma källa.

## Gränssnitt

- En regel per rubrik `### R-BFL-NN: <kort namn>` med raderna `Källa:`, `Gäller:`,
  `Regel:` och vid behov `Parametrar:` (namn, värde, enhet).
- Senareläggningen gäller inte presentationen i registreringsordning av kontanta in- och
  utbetalningar (BFNAR 2013:2 p. 3.6–3.8). Regeln säger det, och att varje frist har sina
  egna villkor. Med kontantmetoden räknas fristen från betalningen (p. 3.15).
- Regeln om rättelse skiljer på vad lagen kräver och att appen bara rättar med en ny
  verifikation, som är strängare.
- Osäkra tolkningar markeras `Att verifiera:`.

## Utanför

- Moms (`regelverk/moms`) och BAS (`regelverk/bas`).
- K2/K3-reglernas innehåll. Bara att de styr vilket bokslut som görs.
