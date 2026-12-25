---
id: minne/foretagsprofil
titel: Företagsprofil per tenant med godkända ändringar
status: klar för bygg
beroenden: [regelverk/foretagsprofil, data/schema, karna/perioder]
äger:
  - src/my_accountant/memory/profile.py
  - migrations/versions/*_foretagsprofil.py
  - tests/memory/test_profile.py
kontext:
  - specs/regelverk/foretagsprofil.md
  - docs/adr/0007-minne-per-tenant.md
  - docs/adr/0009-fortnox-ar-master.md
  - docs/ordlista.md
ensam: true
---

# Företagsprofil per tenant

## Mål

Varje tenant har en företagsprofil enligt mallen, versionerad i databasen bakom RLS.
Kalendern, blanketterna och bokföringen läser samma profil, så att en uppgift om bolaget
bara finns på ett ställe. Claude kan föreslå ändringar, men bara en ändring som Emil har
godkänt gäller.

## Checklista

- Vem: `mcp/onboarding`, `mcp/kalender`, `mcp/blanketter` och agentgraferna läser. Emil
  godkänner.
- Startar: onboardingen av ett bolag, ett förslag till ändring eller en läsning.
- Bolagsformer: AB och enskild firma, med obligatoriska fält enligt mallen.
- Bokföringsmetod: gäller från ett räkenskapsårs första dag.
- Lagregler: en enskild firma har kalenderår (BFL 3 kap. 1 §).
- Oåterkalleligt: migreringen i produktion. Noden kör den bara mot testdatabaser. En
  ändring av profilen ångras med en ny version.
- Test: scenarierna plus invarianter: en version ändras aldrig efter att den sparats, ett
  förslag som inte är godkänt syns aldrig i den gällande profilen, varje dag har högst ett
  värde per fält, och ingen profil syns för en annan tenant.

## Gränssnitt

- `CompanyProfile`: `version`, `approved_by`, `approved_at` och fälten i mallen. Ett fält
  som ändras över tiden är en lista med värden och startdatum.
- `on(day) -> ProfileValues`: värdena en viss dag. Ett obligatoriskt fält som saknar värde
  den dagen ger felet `INCOMPLETE_PROFILE` med fältets namn, aldrig ett antaget värde.
- `ProfileStore`, i en `tenant_session`:
  - `current() -> CompanyProfile | None` och `history()`.
  - `propose(changes, reason, proposed_by) -> ProfileProposal`: ändrade fält med gammalt
    och nytt värde. Ett ogiltigt värde avvisas med fältets namn.
  - `approve(proposal_id, approved_by) -> CompanyProfile`: en ny version. Bygger förslaget
    på en äldre version än den gällande blir det felet `OUTDATED_PROPOSAL`.
  - `reject(proposal_id, rejected_by)`.
- Den första versionen måste ha alla obligatoriska fält.
- Räkenskapsår läses ur kopian av Fortnox. Stämmer de inte med `year_end_month` gäller
  Fortnox, och `differences(financial_years)` säger vad som skiljer.
- Organisationsnumret kan vara ett personnummer. Det skrivs aldrig i loggar eller
  felmeddelanden.

## Utanför

- Att samla in uppgifterna och visa dem för Emil (`mcp/onboarding`).
- Bokföringsmallar (`minne/bokforingsmallar`).
- Att räkna ut frister (`karna/regelmotor`, `karna/kalender`).
