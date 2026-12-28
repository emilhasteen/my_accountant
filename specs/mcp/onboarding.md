---
id: mcp/onboarding
titel: Lägg in och ändra ett bolags uppgifter via Claude
status: klar för bygg
beroenden: [mcp/lasverktyg, minne/foretagsprofil]
äger:
  - src/my_accountant/mcp/onboarding_tools.py
  - tests/mcp/test_onboarding_tools.py
kontext: [docs/arkitektur.md, specs/minne/foretagsprofil.md, regelverk/foretagsprofil.md]
ensam: false
---

# Onboarding av ett bolag

## Mål

Claude frågar Emil om de uppgifter som resten av appen behöver, till exempel momsperiod
och om bolaget är arbetsgivare, och sparar dem i företagsprofilen när han har bekräftat.
Samma verktyg används när något ändras senare. Det fungerar innan bolaget är kopplat till
Fortnox.

## Checklista

- Vem: Emil via Claude. En läsare kan se uppgifterna men inte ändra dem.
- Startar: ett verktygsanrop när bolaget är nytt eller när en uppgift ska ändras.
- Bolagsformer: AB och enskild firma, med obligatoriska uppgifter enligt mallen.
- Bokföringsmetod: en av uppgifterna.
- Lagregler: inga egna. Uppgifterna styr vilka frister som gäller
  (`regelverk/frister`).
- Oåterkalleligt: inget. Profilen är versionerad, och inget skrivs till Fortnox.
- Test: scenarierna via MCP-klienten. Invariant: en uppgift som saknas blir en fråga och
  får aldrig ett antaget värde.

## Gränssnitt

- `visa_bolagsuppgifter()`: varje fält i mallen med värde, från vilket datum det gäller,
  och frågan att ställa för det som saknas.
- `foresla_bolagsuppgifter(uppgifter, anledning)`: ett förslag med gammalt och nytt värde
  per fält. Ett fält som ändras över tiden har ett startdatum, så att äldre perioder inte
  räknas om. Inget gäller ännu.
- `godkann_bolagsuppgifter(forslag)`: en ny version av profilen. Claude anropar det först
  när Emil har sett förslaget och sagt ja.
- Verktygen bygger på `ProfileStore` och lämnar dess fel vidare med fältets namn.
- Organisationsnumret för en enskild firma är ett personnummer och visas bara i
  `visa_bolagsuppgifter` och i förslaget, aldrig i ett felmeddelande.

## Utanför

- Att hämta uppgifter från Fortnox (`fortnox/bolagsuppgifter`).
- Tidigare års bokföring (`fortnox/sie-avstamning`).
- Kalendern (`mcp/kalender`) och profilens lagring (`minne/foretagsprofil`).
