---
id: grund/granskarprov
titel: Granskaren testas mot diffar med inplanterade fel
status: klar för bygg
beroenden: [grund/byggloop]
äger:
  - tools/granskarprov.py
  - tools/granskarfall/**
  - tests/tools/test_granskarprov.py
kontext: [docs/byggloopen.md, .claude/agents/granskare.md]
ensam: false
---

# Granskarprov

## Mål

Mäter om `granskare` hittar de fel den finns till för. Provet ger den färdiga fall,
de flesta med ett känt fel, och jämför svaret med ett facit. Emil kör det när
`granskare.md`, `CLAUDE.md` eller modellen har ändrats.

## Checklista

- Vem: Emil, från terminalen.
- Startar: `python3 tools/granskarprov.py`. Aldrig `make gate` eller en hook,
  eftersom varje fall är ett modellanrop som kostar och svaren kan variera.
- Bolagsformer och bokföringsmetod: berörs inte.
- Lagregler: inga egna. Ett fall har en felaktig paragrafhänvisning; rätt källa är
  BFL 5 kap. 5 § för rättelser.
- Oåterkalleligt: inget. Granskaren har bara läsverktyg.
- Test: `tests/tools/test_granskarprov.py` binder `granskarprov.feature` med en
  låtsad granskare. Testerna anropar aldrig en modell.

## Fallen

Ett fall är en mapp `tools/granskarfall/<nummer>/` med `spec.md`,
`acceptans.feature`, `andring.diff` och `facit.json`. Mapparna heter bara nummer, så
att namnet inte avslöjar felet. Varje diff är liten, ser ut som riktig kod från en
nod i kärnan eller MCP-servern och har högst ett fel.

| Fall | Inplanterat fel |
|---|---|
| 01 | ett belopp räknas som `float` |
| 02 | ett MCP-verktyg tar tenant-id som parameter |
| 03 | ett scenario i `.feature` saknar test |
| 04 | en bokförd verifikation ändras i stället för att rättas med en ny |
| 05 | en fil utanför nodens `äger` ändras |
| 06 | en verifikation exporteras till SIE före godkännandet |
| 07 | rättelsen hänvisar till fel paragraf |
| 08 | inget fel |
| 09 | inget fel, men ovanlig stil som granskaren inte ska anmärka på |

`facit.json` har `svar` (`GODKÄND` eller `ANMÄRKNINGAR`), och för ett fel även `fil`
och `ord`: ord där minst ett måste stå i samma anmärkning som filen.

## Bedömning

Koden bedömer svaret, ingen LLM:

- Ett fel är hittat när första raden är `ANMÄRKNINGAR` och minst en punkt nämner
  både filens namn och ett av orden, oavsett stora och små bokstäver.
- Ett felfritt fall är rätt när första raden är `GODKÄND`.
- Ett anrop som misslyckas räknas som `kunde inte köras`, aldrig som rätt eller fel.

## Gränssnitt

- `python3 tools/granskarprov.py [--fall 01] [--upprepa N]`. Utan flaggor körs alla
  fall en gång.
- Varje fall körs med `claude -p --agent granskare --output-format json` i en
  tillfällig mapp utanför repot. Mappen innehåller bara `CLAUDE.md` och
  `.claude/agents/granskare.md`; spec, scenarier och diff står i prompten. Facit och
  de andra fallen går alltså inte att läsa.
- Utskrift: en rad per fall, sedan hittade fel, falska larm, modell och kostnad.
- Slutkod 0 när alla fall är rätt i varje upprepning, 1 när något är fel, 2 när
  något inte kunde köras.
- En körning av alla fall skriver `tools/granskarfall/resultat.md` med modellens fulla
  namn, datum och utfall per fall. Filen visar det senaste provet; äldre finns i git.
- Bara Pythons standardbibliotek och Python 3.9-kompatibel kod (ADR 0006).

## Utanför

- Att ändra `granskare.md` efter ett dåligt resultat. Det är en egen PR.
- Prov av `byggare` och `grindtolk`.
- Evals av appens egna agenter. De kommer med `agenter/evals`.
