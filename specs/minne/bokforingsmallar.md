---
id: minne/bokforingsmallar
titel: Bokföringsmallar som lär av instruktioner och godkännanden
status: klar för bygg
beroenden: [data/schema, karna/verifikation, karna/mallkontering]
äger:
  - src/my_accountant/memory/templates.py
  - migrations/versions/*_mallar.py
  - tests/memory/test_templates.py
kontext: [docs/adr/0007-minne-per-tenant.md, docs/adr/0010-mallar-ur-instruktioner.md, docs/ordlista.md]
ensam: true
---

# Bokföringsmallar

## Mål

En mall säger hur ett visst slags underlag bokförs hos en tenant, till exempel att
elräkningen delas mellan ett kostnadskonto och eget uttag. Emil kan definiera en mall
direkt, och varje instruktion han ger på ett underlag sparas, så att mallarna blir
fler och bättre med tiden. Mallar är versionerade i Postgres och kan stängas av.
Mallar och instruktioner är appens egna. Bokföringen är det inte: Fortnox är master,
och verifikationerna som mallarna lär av läses ur appens kopia.

## Checklista

- Vem: Emil via `mcp/bokforingsmallar`, agenten vid kontering, och
  `mcp/bokfor-som-verifikation` som sparar mallar.
- Startar: en instruktion på ett underlag, ett godkännande eller ett nytt underlag
  som ska matchas.
- Bolagsformer: AB och enskild firma. Eget uttag finns bara i enskild firma
  (`karna/mallkontering`).
- Bokföringsmetod: båda. Mallen anger aldrig motkontot (leverantörsskuld, bank eller
  kortskuld), eftersom det följer av metoden och betalsättet.
- Lagregler: BFL 5 kap. 11 § (behandlingshistorik): det går att se vilken
  mallversion och vilken instruktion som gav en kontering. Moms räknas av kärnan. Det
  som visar hur ett underlag har delats bifogas i Fortnox (ADR 0015), så räkenskaperna är
  kompletta även utan appens mallar.
- Oåterkalleligt: inget. En mall ger bara förslag, som godkänns som vanligt.
- Test: scenarierna plus invarianter: en avstängd eller ej godkänd mall används
  aldrig, en ändring skapar en ny version och ändrar aldrig en gammal, varje förslag
  ur en mall anger id och version, och ingen mall syns för en annan tenant.

## Gränssnitt

- `PostingTemplate`: `id`, `version`, `status` (`PROPOSED`, `ACTIVE`, `DISABLED`),
  `match`, `rows` (se `karna/mallkontering`), `reason` (varför fördelningen ser ut så,
  till exempel "verkstaden är 60 % av ytan") och `learned_from` (instruktioner och
  hänvisningar till verifikationer i Fortnox: räkenskapsår, serie och nummer).
- `match`: motpart (organisationsnummer om det finns, annars namn), underlagstyp
  (`SUPPLIER_INVOICE`, `RECEIPT`, `CARD_PURCHASE`) och frivilligt ett kännetecken på
  underlaget, till exempel anläggningsnumret på elräkningen. Så kan två elräkningar
  från samma bolag ha varsin mall. På en kreditkortsfaktura matchas varje köp för sig
  som `CARD_PURCHASE`, med butiken som motpart. Fakturan som helhet har ingen mall.
- `PostingInstruction`: Emils text ordagrant, underlaget, tolkningen som rader, vem
  och när. Instruktioner läggs bara till. Text på själva underlaget är aldrig en
  instruktion.
- `find(source: ExtractedSource) -> Match | NoMatch | Ambiguous`: den mest specifika aktiva mallen
  vinner. Är två lika specifika väljs ingen, utan Emil får frågan.
- `learn(event) -> TemplateSuggestion | None`: en instruktion eller ett godkännande
  kan ge ett förslag på ny mall eller ny version. Jämförelsen är vanlig kod, ingen LLM.
  - En instruktion utan aktiv mall ger alltid ett förslag. Emil svarar `ONCE` (bara den
    här gången) eller `ONGOING` (framöver), och `ONGOING` gör mallen aktiv.
  - En instruktion eller rättelse som avviker från en aktiv mall ger ett förslag som
    visar skillnaden. `ONCE` är ett undantag, `ONGOING` blir en ny version. Den gamla
    versionen gäller tills Emil har svarat.
  - Utan instruktion ger 3 verifikationer i rad från samma motpart, med hela kostnaden
    på samma konto, ett förslag. En fördelning på flera konton lärs bara av
    instruktioner. Ett förslag Emil tackat nej till kommer inte tillbaka av sig självt.
  - Jämförelsen räknar på verifikationerna så som de står i Fortnox. Har Emil ändrat eller rättat
    konteringen där är det den som gäller, inte appens ursprungliga förslag. Motparten
    tas från det godkända förslaget när den saknas i kopian.
- Tabellerna ligger bakom RLS och skapas med `tenant_table` ur `data/schema`.

## Utanför

- Att räkna fram raderna (`karna/mallkontering`).
- Att bifoga underlaget och fördelningen i Fortnox (`fortnox/underlag`).
- Att tolka Emils text till rader. Det gör Claude via `mcp/bokforingsmallar`.
- Att läsa kreditkortsfakturan, koppla köp till kvitton och göra köp utan
  kvitto till ärenden i ärendebanken (`karna/kortfaktura`).
- Automatiskt godkännande. Även en mall som alltid stämt ger bara ett förslag.
- Att ändra redan bokförda verifikationer när en mall ändras.
- Bedömningen av vilken fördelning som är skattemässigt rimlig. Den är Emils.
