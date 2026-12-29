---
id: minne/organisationsnummer
titel: Organisationsnumret får läggas in senare, och personnummer aldrig via Claude
status: klar för bygg
beroenden: [minne/foretagsprofil, mcp/onboarding, drift/server]
äger:
  - src/my_accountant/memory/profile.py
  - src/my_accountant/mcp/onboarding_tools.py
  - src/my_accountant/admin_number.py
  - regelverk/foretagsprofil.md
  - drift/admin
  - drift/README.md
  - tests/memory/test_profile.py
  - tests/mcp/test_onboarding_tools.py
  - tests/regelverk/test_foretagsprofil.py
  - tests/drift/test_number.py
  - tests/mcp/test_new_company.py
  - tests/mcp/test_all_companies.py
  - tests/mcp/test_calendar_tools.py
kontext:
  - docs/adr/0007-minne-per-tenant.md
  - docs/adr/0019-uppgifter-nar-bolaget-skapas.md
  - specs/minne/foretagsprofil.md
  - specs/mcp/onboarding.md
ensam: true
---

# Organisationsnumret kan vänta

## Mål

Ett bolags uppgifter kan sparas och kalendern visas utan organisationsnummer. Numret
styr bara huvudet på deklarationsblanketterna, ingen frist. För en enskild firma är
numret ett personnummer. Det tas aldrig emot av Claude och visas aldrig för Claude, utan
Emil skriver in det på servern när det behövs.

## Checklista

- Vem: Emil, via Claude för allt utom ett personnummer, som läggs in på servern.
- Startar: ett förslag på bolagets uppgifter, eller kommandot på servern.
- Bolagsformer: AB får lägga in numret via Claude som i dag. Enskild firma får det inte.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna.
- Oåterkalleligt: numret kan inte ändras när det är inlagt. Därför skrivs det två gånger
  och kontrollsiffran prövas innan det sparas.
- Test: scenarierna via MCP-klienten och kommandot mot riktig Postgres. Invariant: ett
  personnummer finns aldrig i ett verktygssvar, ett felmeddelande eller en logg.

## Gränssnitt

- I mallen `regelverk/foretagsprofil.md` blir organisationsnumret inte obligatoriskt. Övriga
  obligatoriska uppgifter krävs fortfarande i den första versionen.
- `CompanyProfile.organisation_number` är `None` tills numret är inlagt. Den som behöver
  numret, till exempel en blankett, säger att det saknas och gissar aldrig.
- `foresla_bolagsuppgifter` avvisar organisationsnumret för en enskild firma med felet
  `NOT_VIA_CLAUDE`, som säger hur det läggs in. Felet upprepar aldrig numret.
- `visa_bolagsuppgifter` visar numret för ett AB. För en enskild firma svarar det bara om
  numret är inlagt. Saknas det står det under `saknas` med hur det läggs in, inte som en
  fråga att ställa.
- `./admin nummer` på servern listar bolagen som saknar nummer. Emil väljer ett och skriver
  numret två gånger. Det syns inte på skärmen och tas inte emot som argument, så att det
  inte hamnar i kommandohistoriken. Kommandot sparar en ny version av profilen.
- Har bolaget ännu inga uppgifter säger kommandot att de ska läggas in först.

## Utanför

- En sida i webbläsaren för numret. Den kan byggas ovanpå `api/webbinloggning` när den finns.
- Att hämta numret från Fortnox (`fortnox/bolagsuppgifter`).
- Att ta bort nummer som redan har skrivits i en chatt.
