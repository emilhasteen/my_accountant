---
id: minne/arenden
titel: Ärendebank för utestående frågor per bolag
status: utkast
beroenden: [data/schema]
äger:
  - src/my_accountant/memory/cases.py
  - tests/memory/test_cases.py
kontext: [docs/adr/0007-minne-per-tenant.md, regelverk/README.md, docs/ordlista.md]
ensam: false
---

# Ärendebanken

## Mål

Ett ärende är något som Emil behöver reda ut eller göra klart, till exempel en
oförklarad post från förra årets bokslut. Banken sparar ärendena med metadata i
databasen, så att de går att hitta med en vag fråga och arbeta vidare med mellan
sessioner. Den inklistrade texten sparas ordagrant, och varje ärende pekar på
stycket det kommer från.

## Checklista

- Vem: `mcp/arenden`, senare agentgraferna.
- Startar: ett anrop från ett MCP-verktyg.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: berörs inte.
- Lagregler: uppgifter som behövs för att följa och förstå hur en bokföringspost har
  behandlats är räkenskapsinformation (BFL 1 kap. 2 § 9 c) och ska bevaras till och
  med sjunde året efter kalenderåret då räkenskapsåret avslutades (BFL 7 kap. 2 §).
  Därför kan ärenden stängas men inte raderas.
  `Att verifiera:` när en arbetsanteckning i ett ärende räknas dit.
- Oåterkalleligt: inget. Alla ändringar sparas som händelser, och ett stängt ärende
  kan öppnas igen.
- Test: scenarierna plus invarianter: råtexten är oförändrad efter varje operation,
  varje tecken i råtexten utom blanksteg är täckt av ett ärende eller redovisas som
  otäckt, och ett ärendes nuläge går att räkna fram ur dess händelser.

## Gränssnitt

- `CaseIntake`: en inklistrad text, ordagrant, med tidpunkt och vem som klistrade in.
- `Case`: `number` (löpnummer per bolag), `title`, `summary`, `status`, `kind`,
  `financial_year`, `counterparty`, `accounts`, `amounts` (öre), `voucher_refs`,
  `tags`, `next_step` och `source_spans` (positioner i råtexten).
- `status`: `OPEN` (öppet), `WAITING` (väntar på någon annan), `CLOSED` (klart).
- `kind`: `UNEXPLAINED_ITEM` (oklar post), `MISSING_DOCUMENT` (underlag saknas),
  `CORRECTION` (ska rättas), `QUESTION` (fråga till revisor eller myndighet),
  `TASK` (att göra) eller `OTHER`.
- `CaseEvent`: anteckning, ändrad metadata eller ändrad status, med tidpunkt och vem.
  Händelser läggs bara till.
- `split(intake, drafts) -> SplitResult`: skapar ärendena och returnerar dem samt
  `uncovered`, de stycken i råtexten som inget ärende täcker. Antingen sparas alla
  ärenden eller inget.
- Ett belopp, konto eller verifikationsnummer som inte finns i ärendets källstycke
  underkänns med felet `NOT_IN_SOURCE`. Belopp jämförs som öre, så `12 500 kr` och
  `12500,00` är samma belopp. Okänd metadata lämnas tom.
- `search(text, filters) -> list[CaseHit]`: svensk fulltextsökning och
  felstavningstålig sökning i titel, sammanfattning, källstycke, motpart och
  anteckningar. Filtrerar på status, typ, räkenskapsår, motpart, konto och tagg.
  Stängda ärenden kommer med och visar sin status.
- Tabellerna ägs av `data/schema` och ligger bakom RLS.

## Utanför

- Att dela upp texten i ärenden. Det gör Claude via `mcp/arenden`.
- Sökning med embeddings (`minne/liknande-verifikationer`).
- Återkommande skyldigheter med frist, som momsdeklarationer. De är inte ärenden.
- Bokföring. Ett ärende ändrar aldrig journalen.

## Öppna frågor

1. Vad ska du kunna lägga in? A) bara text som du klistrar in (rekommenderas, minst
   att bygga), B) A plus filer som PDF, Excel och mejl, som bilaga till ärendet.
