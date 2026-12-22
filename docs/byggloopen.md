# Byggloopen: så byggs appen

Appen byggs av en loop i Claude Code. Varje varv tar en nod ur byggrafen, bygger
den med tester först och slutar med en PR som Emil mergar. Byggloopen skriver kod;
appens egna agenter bokför. De två hålls isär. Beslutet finns i
[ADR 0006](adr/0006-byggloopen.md).

## Delarna

| Del | Var | Uppgift |
|---|---|---|
| `/bygg` | `.claude/skills/bygg/SKILL.md` | väljer nod, startar byggare, kör grindar, öppnar PR |
| `/bygg ny`, `förfina` | `.claude/skills/bygg/forfina.md` | gör en idé till en byggbar nod tillsammans med Emil |
| `/stada` | `.claude/skills/stada/` | hittar motsägelser mellan kontextfiler |
| `byggare` | `.claude/agents/byggare.md` | bygger en nod i en egen worktree (Sonnet) |
| `granskare` | `.claude/agents/granskare.md` | ser bara diff och spec (Opus) |
| `grindtolk` | `.claude/agents/grindtolk.md` | sammanfattar röda grindar kort (Haiku) |
| Hooks | `.claude/settings.json` | PreToolUse låser filer, Stop/SubagentStop kör grinden |
| Verktyg | `tools/bygg.py` | graf, reservation, grind, körningstillstånd |
| CI | `.github/workflows/grind.yml` | samma `make gate`; avstängd tills vidare, körs bara manuellt |

## Byggrafen

Grafen är headrarna i `specs/**/*.md`, och git är sanningen. Det finns ingen
separat grafdatabas. Formatet står i [specs/README.md](../specs/README.md).
Status: `idé` → `utkast` → `klar för bygg` → `byggd`. En nod är redo när den är
`klar för bygg` och alla beroenden är `byggd`; bara sådana noder byggs. Status
ändras till `byggd` i samma PR som bygger noden, och merge är det som gör den byggd.

Lägga till noder utan att starta dem: `/bygg ny --idé` följt av en lista, en idé
per rad. Varje rad blir en spec med status `idé`, i en enda PR, utan frågor och
utan kod. `/bygg förfina <nod>` eller `förfina alla` tar dem vidare senare.

## Ett varv för en nod

1. **Välj.** `bygg.py reservera` tar noden atomärt i körningstillståndet.
2. **Worktree.** En `byggare` startar i en egen worktree och kör `bygg.py starta <nod>`,
   som kopplar worktreen till noden och hämtar `bygg/<nod>` om den redan finns.
   Varje fas är en ny byggare; arbetet förs vidare på grenen.
3. **Fas tester.** Byggaren skriver tester ur nodens `.feature` och invarianttester.
   Hooken tillåter bara filer under `tests/`. Grinden kräver att testerna är **röda**.
4. **Fas godkännande.** Loopen visar testerna för Emil och frågar med flerval.
5. **Fas implementation.** Testerna är nu låsta. Byggaren skriver koden tills grinden är grön.
6. **Fas granskning.** `granskare` läser diffen och specen, inget annat.
7. **PR.** `bygg.py byggd <nod>` sätter status, byggaren committar och pushar,
   loopen öppnar PR:en. CI kör grinden igen.

Under hela varvet låser PreToolUse-hooken `specs/`, `regelverk/`, `CLAUDE.md`,
`.claude/` och befintliga ADR:er, och allt utanför nodens `äger`. Byggaren kan
alltså inte flytta målstolparna. CI:s `diffvakt` kontrollerar samma sak på grenen.

## Varv och stopp

Ett varv är ett försök att bli klar. En röd grind när byggaren vill sluta, eller
en underkänd granskning, kostar ett varv. Efter **3 varv** går noden till fas
`fast`, loopen stannar och frågar Emil. Tredje försöket körs på Opus.
En agent som misslyckats tre gånger har oftast fel förutsättningar i specen.

## Från vag idé till byggbar nod

`/bygg gör en ny knapp` byggs aldrig direkt. Den behandlas som `/bygg ny`:

- En "knapp" blir nästan alltid ett MCP-verktyg eller en API-åtgärd. Appen har inga knappar.
- Befintliga specar läses först. Finns en nästan likadan nod föreslås en ändring av den.
- Utkastet bedöms mot en fast checklista (se `.claude/skills/bygg/forfina.md`).
- Varje öppen punkt blir en flervalsfråga med ett rekommenderat svar, 3 till 5 per
  runda. Emil svarar med en bokstav per fråga.
- `utkast` blir `klar för bygg` först när checklistan är besvarad och det finns
  Gherkin-scenarier på svenska.
- En spec som inte ryms i en nod på några hundra rader delas i barnnoder.
- Specen mergas i en egen PR (`spec/<nod>`) innan någon kod skrivs.

## Parallella loopar

`/bygg --parallel 3` startar tre byggare samtidigt:

- Bara noder vars beroenden är klara och vars `äger` inte överlappar.
- En worktree och en gren per nod.
- Reservationen sker i en skrivtransaktion i SQLite, så två loopar tar aldrig samma nod.
- En PR per nod. Grindarna körs igen mot senaste `main` innan merge.
- Noder med `ensam: true` (schema och migreringar, BAS-kontoplanen, regelmotorn)
  körs bara när inget annat körs.

Börja med en loop tills grindarna och specformatet har satt sig.

## Körningstillstånd

`.bygg/körning.db` i huvudcheckouten (ignoreras av git): fas, varv, worktree, gren,
senaste grind, tokens och kostnad per nod. Den finns bara för att kunna återuppta en
avbruten körning och för `/bygg status`. Den kan raderas utan att något går förlorat.

## Ren kontext

- Nuläge, inte logg. En spec beskriver hur det är nu. Historiken finns i git.
- En ADR redigeras aldrig. Ett nytt beslut ersätter det gamla.
- Byggaren får `CLAUDE.md`, nodens `kontext`-filer och stubbar (`.pyi`) för
  beroendena. Inget annat.
- Ny subagent per nod. Ingen chatt bärs över mellan noder.
- Lärdomar landar i samma PR, som en ny ADR. En önskad specändring skrivs i
  PR-beskrivningen och blir en egen spec-PR.

## Tokeneffektivitet

- Grinden skriver högst cirka 40 rader. Hela loggen ligger i `.bygg/grind.log`.
- Beroenden skickas som stubbar, inte källkod.
- Små noder: en diff på några hundra rader.
- Stabilt prefix: inga datum eller körnings-id i `CLAUDE.md`.
- Modell per subagent i frontmatter: Haiku för grindtolk, Sonnet för byggare,
  Opus för granskning, planering och tredje varvet. Skriv alias (`opus`), inte version.
- `/bygg status` visar de dyraste noderna. En nod som kostar mycket mer än snittet
  är en kandidat att dela upp.
