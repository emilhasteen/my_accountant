---
id: regelverk/frister
titel: Frister för moms, arbetsgivardeklaration, preliminärskatt och bokslut
status: utkast
beroenden: []
äger:
  - regelverk/frister.md
  - tests/regelverk/test_frister.py
kontext: [regelverk/README.md, docs/adr/0004-regelverk-som-versionerad-data.md]
ensam: false
---

# Frister som kontextfil

## Mål

`regelverk/frister.md` beskriver vilka återkommande skyldigheter ett bolag har mot
Skatteverket och Bolagsverket, när de infaller och vad som avgör datumet. Varje
frist har källa och parametrar, så att en ändrad frist blir data och inte kod.

## Checklista

- Vem: `karna/kalender` räknar på reglerna, agenten förklarar dem.
- Startar: läses när en nod har filen i `kontext`.
- Bolagsformer: AB och enskild firma. Skillnader anges per frist.
- Bokföringsmetod: påverkar inte fristerna.
- Lagregler: se tabellen. Paragraferna kontrolleras mot lagtexten innan noden är
  klar för bygg.
- Oåterkalleligt: inget.
- Test: varje frist har källa, villkor och scenario som citerar samma källa.

## Frister

Dagarna är hämtade från Skatteverkets webbplats och SKV 408 utgåva 13 i december
2026, stämman från lagtexten. "Större" är beskattningsunderlag för moms över 40 mnkr per år.

| Aktivitet | Gäller | Senast | Källa |
|---|---|---|---|
| Moms, månad | alla | den 12:e i andra månaden efter perioden, den 17:e i januari och augusti | SFL 26 kap. |
| Moms, månad | större | den 26:e i månaden efter perioden, den 27:e i december | SFL 26 kap. |
| Moms, kvartal | alla | den 12:e i andra månaden efter kvartalet, den 17:e i augusti | SFL 26 kap. |
| Moms, helår | EF utan EU-handel | den 12 maj året efter | SFL 26 kap. |
| Moms, helår | AB utan EU-handel, digitalt | 12 december, 17 januari, 12 april eller 17 augusti beroende på räkenskapsårets slut | SFL 26 kap. |
| Moms, helår | EU-handel | den 26:e i andra månaden efter beskattningsåret, den 27:e i december | SFL 26 kap. |
| Arbetsgivardeklaration | registrerad arbetsgivare, även utan lön | den 12:e i månaden efter utbetalningen, den 17:e i januari och augusti | SFL 26 kap. |
| Arbetsgivardeklaration | större | den 26:e, den 27:e i december; betalning den 12:e, den 17:e i januari | SFL 26 och 62 kap. |
| Debiterad preliminärskatt | F-skatt eller SA-skatt | den 12:e varje månad, den 17:e i januari och augusti | SFL 62 kap. |
| Debiterad preliminärskatt | större | som ovan, men den 12:e i augusti | SFL 62 kap. |
| Inkomstdeklaration 2 | AB, digitalt | 1 december, 15 januari, 1 april eller 1 augusti beroende på räkenskapsårets slut | SFL 32 kap. |
| Inkomstdeklaration 1 med NE | EF | den 2 maj | SFL 32 kap. |
| Årsstämma | AB | 6 månader efter räkenskapsårets slut | ABL 7 kap. 10 § |
| Årsredovisning till Bolagsverket | AB | 1 månad efter fastställelsen, senast 7 månader efter årets slut | ÅRL 8 kap. |
| Årsbokslut | EF | se `Att verifiera` | BFL 6 kap. |

Infaller en skattefrist på en lördag, söndag eller helgdag flyttas den till nästa vardag.

`Att verifiera:`

- exakta paragrafer i SFL 26, 32 och 62 kap. och ÅRL 8 kap.,
- när årsbokslutet för en enskild firma senast ska vara upprättat,
- om helgregeln även gäller stämman och inlämningen till Bolagsverket, och om
  midsommar-, jul- och nyårsafton räknas som helgdagar,
- hur "större" avgörs under året och första året.

## Gränssnitt

- En frist per rubrik `### R-FRIST-NN: <kort namn>` med raderna `Källa:`, `Gäller:`,
  `Regel:` och `Parametrar:` (namn, värde, enhet), som i `regelverk/bokforingslagen`.

## Utanför

- Frister för löpande bokföring och senareläggning (`regelverk/bokforingslagen`).
- Momsens innehåll och satser (`regelverk/moms`).
- Anstånd som Skatteverket beviljar ett enskilt bolag.

## Öppna frågor

1. Vilka aktiviteter ska med i första versionen?
   A) alla i tabellen: moms, arbetsgivardeklaration, preliminärskatt, bokslut,
   årsstämma, årsredovisning och inkomstdeklaration (rekommenderas),
   B) A plus periodisk sammanställning och kontrolluppgifter,
   C) bara moms, arbetsgivardeklaration, preliminärskatt och bokslut.
