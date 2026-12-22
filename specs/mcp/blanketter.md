---
id: mcp/blanketter
titel: Fråga om fält och fyll i blanketter via Claude
status: utkast
beroenden: [karna/blanketter, mcp/lasverktyg, minne/arenden, minne/foretagsprofil]
äger:
  - src/my_accountant/mcp/form_tools.py
  - migrations/versions/*_blanketter.py
  - tests/mcp/test_form_tools.py
kontext: [docs/arkitektur.md, docs/ordlista.md, regelverk/README.md]
ensam: true
---

# Blanketterna som MCP-verktyg

## Mål

Emil frågar "vad ska stå i ink2 4.6a?" och får regeln, källan och bolagets belopp med
spår till bokföringen. Emil kan också be om hela blanketten för ett år, svara på det som
kräver en bedömning och få ett underlag att föra över till Skatteverket.

## Checklista

- Vem: Emil via Claude.
- Startar: ett verktygsanrop.
- Bolagsformer: AB med INK2 först. Bolagsformen avgör vilka blanketter som visas.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna; varje svar citerar arkivets källa.
- Oåterkalleligt: inget. Verktygen lämnar ingen deklaration och bokför inget. Ett svar kan
  ändras, och tidigare svar sparas med tidpunkt och vem.
- Test: scenarierna, plus att ett bolags svar aldrig syns för ett annat.

## Gränssnitt

- `forklara_falt(nyckel, räkenskapsår)`: rubrik, anvisning, ursprung, källa och bolagets
  belopp om det går att räkna ut. Utan räkenskapsår gäller det senast avslutade.
- `fyll_i_blankett(blankett, räkenskapsår)`: alla fält med belopp, status och spår, och
  först i svaret det som saknar svar. Räknas om vid varje anrop.
- `svara_pa_falt(nyckel, räkenskapsår, värde, motivering)`: sparar en bedömning. Ett
  uträknat fält kan inte skrivas över; fel där rättas i bokföringen eller i arkivet.
- Svaret bygger på kopian av Fortnox och säger när den senast hämtades.
- Inget verktyg tar tenant-id. Servern anropar ingen egen LLM.

## Kopplingar till resten av appen

- Ärendebanken: ett fält som väntar på något kan bli ett ärende med fältets nyckel som
  tagg och räkenskapsåret ifyllt. `forklara_falt` visar öppna ärenden med samma tagg.
  Taggen finns redan i `minne/arenden`, så den noden behöver inte ändras.
- Kalendern: `fyll_i_blankett` visar sista dag ur samma frist som kalendern. Aktiviteten
  bockas av i `mcp/kalender`, aldrig automatiskt för att blanketten är ifylld.
- Bokföringen: leder ett fält till en ny verifikation går den via `mcp/forslagsverktyg`.

## Utanför

- Att lämna deklarationen eller skriva under den.
- SRU-filen. Den blir en egen nod när fältkoderna finns i arkivet.
- Att ändra arkivets regler. Det sker enligt `regelverk/blanketter`.

## Öppna frågor

1. Vad händer med fält som kräver en bedömning och saknar svar? A) Claude frågar direkt,
   och det Emil inte kan svara på blir ett ärende (rekommenderas), B) varje sådant fält
   blir ett ärende direkt, C) de listas bara i blanketten.
