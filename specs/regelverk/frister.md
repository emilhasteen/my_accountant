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
- Lagregler: se tabellerna.
- Oåterkalleligt: inget.
- Test: varje frist har källa, villkor och scenario som citerar samma källa.

## Frister

Kontrollerade mot gällande lagtext i december 2026. "Större" är den som redovisar
moms på ett beskattningsunderlag över 40 mnkr per år, utan unionsinterna förvärv och import.

| Aktivitet | Gäller | Senast | Källa |
|---|---|---|---|
| Moms, månad | ej större | den 12:e i andra månaden efter perioden, den 17:e i januari och augusti | SFL 26 kap. 26 och 27 §§ |
| Moms, månad | större | den 26:e i månaden efter perioden, den 27:e i december | SFL 26 kap. 30 § |
| Moms, kvartal | ej större | den 12:e i andra månaden efter kvartalet, den 17:e i augusti | SFL 26 kap. 26 § |
| Moms, helår | EF utan EU-handel | den 12 maj året efter | SFL 26 kap. 33 a § |
| Moms, helår | AB utan EU-handel, elektroniskt | se nästa tabell | SFL 26 kap. 33 b § |
| Moms, helår | med EU-handel | den 26:e i andra månaden efter beskattningsåret, den 27:e i december | SFL 26 kap. 33 § |
| Arbetsgivardeklaration | ej större | den 12:e i månaden efter utbetalningen, den 17:e i januari och augusti | SFL 26 kap. 26 och 32 §§ |
| Arbetsgivardeklaration | större | den 26:e, den 27:e i december; betalning den 12:e, den 17:e i januari | SFL 26 kap. 30 §, 62 kap. 3 § |
| Debiterad preliminärskatt | F-skatt eller särskild A-skatt | den 12:e varje månad, den 17:e i januari och augusti; större den 12:e i augusti | SFL 62 kap. 4 § |
| Inkomstdeklaration 2 | AB, elektroniskt | se nästa tabell | SFL 32 kap. 2 § |
| Inkomstdeklaration 1 med NE | EF | den 2 maj | SFL 32 kap. 1 § |
| Årsstämma | AB | 6 månader efter räkenskapsårets slut | ABL 7 kap. 10 § |
| Årsredovisning till Bolagsverket | AB | 1 månad efter fastställelsen; förseningsavgift efter 7 månader från årets slut | ÅRL 8 kap. 3 och 6 §§ |
| Årsbokslut | EF | så snart det kan ske, senast 6 månader efter räkenskapsårets slut | BFL 6 kap. 7 § |

Ett AB:s frister vid elektronisk inlämning beror på när beskattningsåret går ut:

| Beskattningsåret går ut | Moms, helår | Inkomstdeklaration 2 |
|---|---|---|
| 31 december | 17 augusti | 1 augusti |
| 30 april | 12 december | 1 december |
| 30 juni | 17 januari | 15 januari |
| 31 augusti | 12 april | 1 april |

Går beskattningsåret ut en annan dag gäller raden för nästa datum i tabellen, även
för preliminärskatten (SFL 3 kap. 5 §).
Preliminärskatten betalas från beskattningsårets andra månad till och med månaden
efter dess utgång.

Infaller sista dagen på en lördag, söndag, annan allmän helgdag, midsommarafton,
julafton eller nyårsafton får åtgärden göras nästa vardag (lagen 1930:173, 2 §).

`Att verifiera:` hur "större" avgörs under året och under bolagets första år.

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
