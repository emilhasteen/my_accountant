---
id: mcp/bokforingsmallar
titel: Ge instruktioner på underlag och hantera mallar via Claude
status: utkast
beroenden: [mcp/forslagsverktyg, minne/bokforingsmallar]
äger:
  - src/my_accountant/mcp/template_tools.py
  - tests/mcp/test_template_tools.py
kontext: [docs/adr/0007-minne-per-tenant.md, docs/ordlista.md]
ensam: false
---

# Instruktioner och mallar via Claude

## Mål

Emil säger hur ett underlag ska konteras, till exempel "60 % verkstaden, resten
privat". Claude gör om det till rader, kärnan räknar, och Emil ser konteringen innan
något sparas. Han kan också definiera, visa, ändra och stänga av mallar i förväg.

## Checklista

- Vem: Emil via Claude.
- Startar: ett verktygsanrop.
- Bolagsformer och bokföringsmetod: alla, se `karna/mallkontering`.
- Lagregler: BFL 5 kap. 11 §. Instruktionen sparas ordagrant.
- Oåterkalleligt: inget. Konteringen blir ett förslag som godkänns som vanligt.
- Test: scenarierna; verktygen tar inget tenant-id.

## Gränssnitt

- `instruera(underlag, text, rader)`: sparar instruktionen och returnerar förslaget,
  uträknat av kärnan, och ett eventuellt mallförslag från `minne/bokforingsmallar`.
- `spara_mall(match, rader, motivering)`: ny mall eller ny version. Svaret visar ett
  räkneexempel på tenantens senaste matchande underlag, om det finns.
- `visa_mallar(filter)`: mallar i klartext, med version, ursprung och hur många gånger
  mallen använts och frångåtts.
- `stang_av_mall(id)` och `aktivera_mall(id)`.
- Ger en mall för el, värme eller hyra momsavdrag frågar verktyget om underlaget gäller
  en stadigvarande bostad. Svaret sparas i mallens motivering.

## Utanför

- Uträkningen (`karna/mallkontering`) och lagringen (`minne/bokforingsmallar`).
- Att kopiera en viss verifikation (`mcp/bokfor-som-verifikation`).

## Öppna frågor

1. Är uppdelningen rätt? A) tre noder: uträkningen i kärnan, minnet och
   MCP-verktygen (rekommenderas, var och en ryms i en liten diff), B) en enda nod.
