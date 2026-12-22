---
id: mcp/onboarding
titel: Onboarding av ett nytt bolag med uppgifter från Fortnox
status: utkast
beroenden: [mcp/lasverktyg, minne/foretagsprofil, fortnox/adapter]
äger:
  - src/my_accountant/mcp/onboarding_tools.py
  - tests/mcp/test_onboarding_tools.py
kontext: [docs/arkitektur.md, docs/adr/0001-fortnox-legal-huvudbok.md]
ensam: false
---

# Onboarding av ett bolag

## Mål

När ett nytt bolag läggs till samlas de uppgifter in som resten av appen behöver:
bolagsform, räkenskapsår, bokföringsmetod, momsperiod, om bolaget är arbetsgivare,
betalar preliminärskatt, handlar inom EU eller har ett momsunderlag över 40 mnkr.
Det som finns i Fortnox hämtas därifrån, resten frågar Claude om. Emil bekräftar allt
innan det sparas i företagsprofilen.

## Checklista

- Vem: Emil via Claude.
- Startar: ett verktygsanrop när bolaget är kopplat till Fortnox. Kan köras igen när
  något ändras, till exempel momsperioden.
- Bolagsformer: AB och enskild firma, med olika obligatoriska uppgifter.
- Bokföringsmetod: hämtas per räkenskapsår och bekräftas.
- Lagregler: inga egna. Uppgifterna styr vilka frister som gäller
  (`regelverk/frister`).
- Oåterkalleligt: inget. Profilen är versionerad, och inget skrivs till Fortnox.
- Test: inspelade Fortnox-svar; en uppgift som saknas blir en fråga och får aldrig
  ett antaget värde.

## Gränssnitt

- `starta_onboarding()`: hämtar från Fortnox och returnerar varje uppgift med värde,
  källa (`Fortnox` eller `saknas`) och vad som återstår att fråga om.
- `spara_onboarding(uppgifter)`: sparar en ny version av profilen efter bekräftelse.
  En ändrad momsperiod får ett startdatum, så att äldre perioder inte räknas om.
- `Att verifiera:` vilka uppgifter Fortnox API lämnar ut. Räkenskapsår och
  bokföringsmetod finns på räkenskapsåret enligt en tredjepartsbeskrivning av API:t.
  Ett fält för momsperiod har inte hittats, så den blir troligen en fråga.

## Utanför

- Inloggningen mot Fortnox (`fortnox/adapter`).
- Kalendern (`mcp/kalender`) och profilens lagring (`minne/foretagsprofil`).

## Öppna frågor

1. Ska ett bolag kunna läggas till utan Fortnox? A) nej (rekommenderas, Fortnox är den
   legala huvudboken enligt ADR 0001), B) ja, då frågar Claude om alla uppgifter.
2. Ska onboardingen även hämta tidigare års bokföring? A) nej, bara uppgifterna om
   bolaget (rekommenderas, importen är en egen nod: `fortnox/sie-avstamning`),
   B) ja, i samma steg.
