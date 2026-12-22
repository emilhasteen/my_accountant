---
id: regelverk/blanketter
titel: Kompetensarkiv för blanketter, format och INK2 sidan 1
status: utkast
beroenden: [regelverk/frister]
äger:
  - regelverk/blanketter/README.md
  - regelverk/blanketter/parametrar.toml
  - regelverk/blanketter/ink2/blankett.toml
  - regelverk/blanketter/ink2/1-huvudblankett.toml
  - tests/regelverk/test_blanketter.py
kontext: [regelverk/README.md, regelverk/frister.md, docs/adr/0004-regelverk-som-versionerad-data.md]
ensam: false
---

# Kompetensarkivet för blanketter

## Mål

`regelverk/blanketter/` samlar hur varje fält på en blankett fylls i: vad fältet betyder,
var värdet kommer ifrån, hur det räknas ut och vilken källa som säger det. Varje fält har
en unik nyckel, till exempel `ink2 1.1`. Nya blanketter läggs till som data i samma format,
utan ny kod. Noden inför formatet och fyller det med INK2:s första sida (1.1 till 1.16).

## Checklista

- Vem: `karna/blanketter` räknar på arkivet, `mcp/blanketter` förklarar det för Emil.
- Startar: läses när en blankett ska fyllas i eller när Emil frågar om ett fält.
- Bolagsformer: anges per blankett. INK2 gäller AB.
- Bokföringsmetod: påverkar bokslutet, inte fälten.
- Lagregler: källan anges per fält. Lagen går före Skatteverkets broschyr. Broschyren
  för INK2 är SKV 294.
- Oåterkalleligt: inget.
- Test: scenarierna, plus att varje fil under `regelverk/blanketter/` följer formatet.

## Gränssnitt

### Nyckeln

- `<blankett> <fält>` med små bokstäver och bokstaven direkt efter siffran: `ink2 1.6a`.
  `INK2 1.6 a` och `ink2 1.6a` är samma nyckel.
- Blankettens namn måste vara med. Både INK2 och INK4 har en punkt 1.1, med olika innehåll.
- INK2, INK2R och INK2S är delar av samma blankett och numreras i en följd. De delar
  prefixet `ink2`, och `del` anger sidan.
- Fält utan nummer får ett namn: `ink2 övriga-upplysningar`.
- Har en punkt både en plusruta och en minusruta är det ett fält med två rutor, som
  `ink2 4.9`. Båda kan vara ifyllda samtidigt.

### Giltighet

- Skatteverket ger ut blanketter per beskattningsperiod efter när beskattningsåret går ut:
  P1 januari till april, P2 maj och juni, P3 juli och augusti, P4 september till december.
  En period skrivs `2025P4`.
- Ett fält har `fran` och ett valfritt `till`. Ändras ett fält avslutas posten och en ny
  med samma nyckel läggs till. Nyckel plus period ger alltid högst en post.
- `ink2 1.16` visar varför: förnybar el i kilowattimmar till och med 2026P3, gåvor i
  kronor från 2026P4 (SKV 294 utgåva 25).
- En period som ingen har kontrollerat ger felet `NOT_VERIFIED`, aldrig förra årets regel.
  `blankett.toml` anger vilka perioder som är kontrollerade och mot vilken utgåva.

### Filerna

- `blankett.toml`: kod, namn, bolagsformer, delar, kontrollerade perioder med källa och
  vilka frister i `regelverk/frister.md` som gäller (INK2: `R-FRIST-10`).
- En fil per del med poster `[[falt]]`: `nyckel`, `del`, `rubrik`, `enhet`, `rutor`, `fran`,
  `till`, `ursprung`, `anvisning` (kort, med egna ord), `kalla`, `sru` och `fragor`.
- `ursprung` säger var värdet kommer ifrån:

| Ursprung | Betyder | Exempel |
|---|---|---|
| `konton` | summan av konton i bokföringen | `ink2 3.1` |
| `falt` | hämtas från eller räknas ut ur andra fält | `ink2 1.1` ur `ink2 4.15` |
| `berakning` | en namngiven beräkning i kärnan med parametrar | `ink2 4.6a` |
| `fortryckt` | Skatteverket har fyllt i det; kontrolleras | `ink2 1.8` |
| `svar` | en bedömning som Emil gör; `fragor` säger vad som avgör | `ink2 4.3c` |

- `parametrar.toml`: värden som ändras med tiden, med källa och giltighet. Exempel:
  statslåneräntan 1,96 % för beskattningsår som går ut 2025 och 2,55 % för 2026.
- `sru` är fältkoden i Skatteverkets filformat, en per ruta. Den får saknas tills den är
  hämtad ur Skatteverkets fältnamnstabell, men aldrig gissas.

## Kopplingar till resten av appen

Delarna hänger ihop genom gemensamma nycklar, inte genom att känna till varandras kod.

| Del | Koppling |
|---|---|
| Bokföring | `konton` pekar på konton i kontoplanen, så varje belopp går att följa till verifikationer |
| Kalender | blanketten anger sin `R-FRIST-NN`, samma id som `CalendarActivity.rule_id` |
| Ärendebank | fältets nyckel används som tagg på ärendet, till exempel `ink2 4.3c` |
| Företagsprofil | bolagsform och räkenskapsår avgör vilka blanketter och perioder som gäller |

## Utanför

- INK2R och INK2S (`regelverk/ink2`) och andra blanketter. En nod per blankett.
- Uträkningen (`karna/blanketter`) och verktygen (`mcp/blanketter`).
- Uppgifter om ett enskilt bolag. De ligger i databasen, aldrig här.

## Öppna frågor

1. Vilka blanketter ska in, och i vilken ordning? A) INK2 komplett först, sedan NE för
   enskild firma, sedan bilagor när ett bolag behöver dem (rekommenderas), B) INK2 och
   momsdeklarationen först, C) INK2, INK4 och NE på bredden direkt.
2. Hur kommer ny kompetens in? A) Claude skriver ett förslag med källa, Emil godkänner det
   som en PR (rekommenderas, följer ADR 0004), B) direkt i databasen via Claude,
   C) allmänna regler enligt A, bolagets egna ställningstaganden i databasen.
