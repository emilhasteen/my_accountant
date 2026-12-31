# Arkitektur i korthet

Källa: designdokumentet "Arkitektur för agentisk bokföringsapp". Beslut som styr
koden finns som ADR:er i [adr/](adr/README.md); den här filen är en karta.

## Grundidé

En deterministisk bokföringskärna som AI-agenter bara når genom typade verktyg.
Agenten producerar förslag med underlag och regelhänvisning. Kärnan validerar dem
mot svensk lag och dubbel bokföring. Oåterkalleliga steg passerar en
godkännandegrind.

## Lagren

Bara agentlagret använder en LLM. Allt under det är vanlig, testbar kod.

| Lager | Ansvar | Sökväg (planerad) |
|---|---|---|
| Gränssnitt | Claude via MCP-verktyg | `src/my_accountant/mcp/` |
| API | FastAPI, idempotensnycklar | `src/my_accountant/api/` |
| Agentgrafer | LangGraph, checkpoints i Postgres, mänskliga avbrott | `src/my_accountant/agents/` |
| Kärna | verifikationer, konton, perioder, moms, regler. Ren Python utan I/O | `src/my_accountant/ledger/`, `src/my_accountant/rules/` |
| Data | Postgres med RLS: kopia av Fortnox, kö för export, appens egna uppgifter | `src/my_accountant/db/`, `migrations/` |
| Integration | läsande Fortnox-adapter bakom ett antikorruptionslager, SIE-export | `src/my_accountant/fortnox/` |

Flöde: du pratar med Claude, som anropar MCP-verktyg. Verktygen går via API:t till
agentgraferna (arbete) eller direkt till kärnan (frågor). Fortnox är master
([ADR 0009](adr/0009-fortnox-ar-master.md)): hämtningen sparar en kopia i databasen,
och appen skriver aldrig till Fortnox
([ADR 0018](adr/0018-appen-skriver-aldrig-till-fortnox.md)). En verifikation som kärnan har
validerat och Emil godkänt köas och exporteras som SIE-fil. Konteringen visas i chatten, och
Emil läser själv in filen i Fortnox
([ADR 0020](adr/0020-filen-och-konteringen-ar-allt-appen-lamnar.md)).
Appen är aldrig master för räkenskaperna: underlag som bokföringen kräver ska finnas i
Fortnox ([ADR 0015](adr/0015-appen-ar-aldrig-master.md)).

## Principer för agentgraferna

- En router överst. Rena frågor går direkt till API:t utan graf.
- LLM-steg varvas med deterministiska kontroller. Varje loop har ett maxantal varv.
- Kärnan underkänner med strukturerade fel ("obalans 12,50 kr"), och agenten försöker igen.
- Karantän för underlag: extraktion i en LLM utan verktyg som bara returnerar
  schemavaliderad data, så att text på en faktura aldrig styr agenten.
- Verktygen tar inget tenant-id. Servern bestämmer tenant ur adressen eller bolagskoden
  ([ADR 0021](adr/0021-en-anslutning-bolaget-valjs-i-chatten.md)).
- Checkpoint efter varje nod, så att en graf kan vänta i dagar på godkännande.
- Inlärning genom förslag: mönster blir ändringar i företagsprofilen som Emil godkänner.
- Varje förslag bär källdokument, regelhänvisning, liknande verifikationer och konfidens.

## Grafkatalog

| Graf | Startar när | Oåterkalleligt steg |
|---|---|---|
| Underlag till verifikation | nytt underlag i inkorgen | export till SIE |
| Bankavstämning | nya bankrader | export av matchningar till SIE |
| Momsrapport | momsperiodens slut | inget; deklarationen lämnas hos Skatteverket |
| Periodbokslut | månadens eller kvartalets slut | export till SIE; Emil låser perioden i Fortnox |
| Årsbokslut | räkenskapsårets slut | export till SIE; Emil låser året i Fortnox |

## Multi-tenant

En tenant är ett bokföringsskyldigt subjekt (ett AB eller en enskild firma).
Varje tenant har räkenskapsår, och varje räkenskapsår har egen bokföringsmetod,
momsperiod och regelpaketsversion. En användare kan ha roller i flera tenants.
Företagsprofiler är körtidsdata i databasen, aldrig filer i repot. Kompetensen om
blanketter är gemensam för alla tenants ([ADR 0011](adr/0011-blankettkompetens-i-databasen.md)).

## Modeller i appen

Claude Opus 5.6 för planering och svåra bedömningar, Claude Sonnet 5.6 eller
Haiku 5.5 för extraktion och klassning i volym. Modellvalet ligger i
konfiguration, så att evals avgör.

Opus 5.6 kräver att Anthropic lagrar indata och utdata i 30 dagar. Ett vanligt
API-konto uppfyller kravet. Lova därför ingen kund noll datalagring utan att först
byta modell eller få Anthropics godkännande.
