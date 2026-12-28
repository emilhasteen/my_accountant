---
id: minne/arenden
titel: Ärendebank för utestående frågor per bolag
status: byggd
beroenden: [data/schema]
äger:
  - src/my_accountant/memory/cases.py
  - migrations/versions/*_arenden.py
  - tests/memory/test_cases.py
kontext: [docs/adr/0007-minne-per-tenant.md, regelverk/README.md, docs/ordlista.md]
ensam: true
---

# Ärendebanken

## Mål

Ett ärende är något som Emil behöver reda ut eller göra klart, till exempel en
oförklarad post från förra årets bokslut. Banken sparar ärendena med metadata i
databasen, så att de går att hitta med en vag fråga och arbeta vidare med mellan
sessioner. Källtexten sparas ordagrant, och varje ärende pekar på stycket det kommer
från. Kommer innehållet från en fil sparas den tolkade texten, inte filen.

## Checklista

- Vem: `mcp/arenden`, senare agentgraferna.
- Startar: ett anrop från ett MCP-verktyg.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: berörs inte.
- Lagregler: uppgifter som behövs för att följa och förstå hur en bokföringspost har
  behandlats är räkenskapsinformation (BFL 1 kap. 2 § 9 c) och ska bevaras till och
  med sjunde året efter kalenderåret då räkenskapsåret avslutades (BFL 7 kap. 2 §).
  Leder ett ärende till en bokföring hör uppgifterna hemma i Fortnox, bifogade till
  verifikationen (ADR 0015). Ärendebanken är inget arkiv, men ärenden kan ändå bara
  stängas och aldrig raderas, så att historiken finns kvar.
- Oåterkalleligt: inget. Alla ändringar sparas som händelser, och ett stängt ärende
  kan öppnas igen.
- Test: scenarierna plus invarianter: råtexten är oförändrad efter varje operation,
  varje tecken i råtexten utom blanksteg är täckt av ett ärende eller redovisas som
  otäckt, och ett ärendes nuläge går att räkna fram ur dess händelser.

## Gränssnitt

- `CaseIntake`: källtexten, ordagrant, med tidpunkt, vem som lade in den, `kind`
  (`PASTED` eller `FILE`) och för filer `source_name`, filens namn. För en fil är texten
  det som Claude har tolkat ur den.
- `Case`: `number` (löpnummer per bolag), `title`, `summary`, `status`, `kind`,
  `financial_year`, `counterparty`, `accounts`, `amounts` (öre), `voucher_refs`,
  `tags`, `next_step`, `related` (nummer på andra ärenden i samma bolag) och
  `source_spans` (positioner i råtexten).
- `status`: `OPEN` (öppet), `WAITING` (väntar på någon annan), `CLOSED` (klart).
- `kind`: `UNEXPLAINED_ITEM` (oklar post), `MISSING_DOCUMENT` (underlag saknas),
  `CORRECTION` (ska rättas), `QUESTION` (fråga till revisor eller myndighet),
  `TASK` (att göra) eller `OTHER`.
- `CaseEvent`: anteckning, ändrad metadata eller ändrad status, med tidpunkt och vem.
  Händelser läggs bara till.
- `CaseVersion`: varje händelse ger ärendet en ny version, numrerad från 1. Versionen har
  händelsen och hela ärendet som det såg ut då. `versions(number)` ger alla, äldst först,
  och `at_version(number, version)` ger ärendet som det var. Versionerna räknas fram ur
  händelserna, så de finns även för ärenden som skapades innan det gick att läsa dem.
- Inget som har lagts in försvinner. Databasen vägrar ändra eller radera händelser och
  källtexter, radera ärenden och byta deras nummer eller källa, för alla roller och
  även för databasens ägare.
- `split(intake, drafts) -> SplitResult`: skapar ärendena och returnerar dem samt
  `uncovered`, de stycken i råtexten som inget ärende täcker. Antingen sparas alla
  ärenden eller inget.
- Ett belopp, konto eller verifikationsnummer som inte finns i ärendets källstycke
  underkänns med felet `NOT_IN_SOURCE`. Belopp jämförs som öre, så `12 500 kr` och
  `12500,00` är samma belopp. Okänd metadata lämnas tom. Kontrollen gäller när ärendet
  skapas. Det som läggs till senare kan komma från annat håll, till exempel en
  verifikation i Fortnox.
- `search(text, filters) -> list[CaseHit]`: svensk fulltextsökning och
  felstavningstålig sökning i titel, sammanfattning, källstycke, motpart och
  anteckningar, även i titlar, sammanfattningar och motparter som har ersatts. Filtrerar på status, typ, räkenskapsår, motpart, konto och tagg.
  Stängda ärenden kommer med och visar sin status. Titel och motpart väger tyngst, sedan
  sammanfattningen och sist källstycket och det som har ersatts. En fråga utan sökbara ord, som "vad var det
  där?", ger alla ärenden med senast ändrade först.
- Andra delar av appen, som att göra-listor, kalendern och blanketter, pekar på ett
  ärende med dess `number`. Numret ändras aldrig och återanvänds aldrig.
- `financial_year` är kalenderåret då räkenskapsåret slutar, så 2025/26 är 2026.
  `voucher_refs` gäller det räkenskapsåret, eftersom Fortnox börjar om numreringen varje år.
- Tabellerna ligger bakom RLS och skapas med `tenant_table` ur `data/schema`.

## Utanför

- Att dela upp texten i ärenden. Det gör Claude via `mcp/arenden`.
- Att spara originalfiler. Underlag som ska arkiveras hör till bokföringen, och
  ärendebanken är inget arkiv för dem.
- Att kontrollera att en fil har tolkats rätt. `NOT_IN_SOURCE` jämför bara med den
  tolkade texten.
- Sökning med embeddings (`minne/liknande-verifikationer`).
- Återkommande skyldigheter med frist, som momsdeklarationer. De är inte ärenden.
- Bokföring. Ett ärende ändrar aldrig journalen.
