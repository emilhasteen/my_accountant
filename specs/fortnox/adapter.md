---
id: fortnox/adapter
titel: Koppla ett bolag till Fortnox, med en klient som bara läser
status: klar för bygg
beroenden: [api/grund, mcp/server, minne/foretagsprofil, drift/server]
äger:
  - src/my_accountant/fortnox/__init__.py
  - src/my_accountant/fortnox/client.py
  - src/my_accountant/fortnox/auth.py
  - src/my_accountant/fortnox/ratelimit.py
  - src/my_accountant/fortnox/connection.py
  - src/my_accountant/mcp/fortnox_tools.py
  - src/my_accountant/mcp/server.py
  - migrations/versions/*_fortnoxkoppling.py
  - drift/compose.yaml
  - drift/exempel.env
  - drift/README.md
  - tests/fortnox/test_client.py
  - tests/fortnox/test_connection.py
  - tests/drift/test_drift.py
kontext:
  - docs/adr/0018-appen-skriver-aldrig-till-fortnox.md
  - docs/adr/0009-fortnox-ar-master.md
  - specs/mcp/server.md
  - specs/grund/byggloop.md
  - specs/drift/server.md
ensam: true
---

# Fortnox-adaptern

## Mål

Emil kopplar ett bolag till Fortnox från Claude. Appen får en klient som bara kan läsa
(ADR 0018) och som döljer Fortnox datamodell för resten av appen.

## Checklista

- Vem: Emil som ansvarig i bolaget, och systemadministratör för det i Fortnox. Klienten
  används av `fortnox/hamtning`.
- Startar: ett verktygsanrop. Ingen koppling skapas eller används av sig själv.
- Bolagsformer: AB och enskild firma. För en enskild firma är organisationsnumret ett
  personnummer och visas aldrig för Claude.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna.
- Oåterkalleligt: inget. Klienten kan inte ändra något i Fortnox, och en koppling kan tas bort.
- Test: ett låtsat Fortnox som tar emot allt som skickas. Invariant: inget annat än `GET`
  når dess API, och varken hemligheter eller tokens finns i svar, fel, loggar eller databas.

## Gränssnitt

### Koppla ett bolag

- `koppla_fortnox(anrop_id)` svarar med en länk till Fortnox. Emil loggar in där, väljer
  bolag och godkänner. Länken har ett slumpat `state` som hör till bolaget, gäller i 15
  minuter och kan användas en gång.
- Länken begär `account_type=service` och behörigheterna `bookkeeping`, `settings`,
  `connectfile` och `companyinformation`, inga fler. `settings` behövs för låst period.
- Fortnox skickar tillbaka webbläsaren till `/fortnox/klar`. Sidan kräver ingen inloggning,
  men gör inget utan ett giltigt `state`. Den byter koden mot en token, läser bolagets
  namn, nummer och `TenantId` i Fortnox, och ber Emil gå tillbaka till Claude.
- Kopplingen är vilande tills Emil har bekräftat den med
  `bekrafta_fortnox(godkand, anrop_id)`. Claude visar först namnet i Fortnox och om
  organisationsnumret är samma som i bolagets uppgifter: `stämmer`, `stämmer inte` eller
  `saknas i bolagets uppgifter`. Numret visas aldrig. Stämmer det inte går kopplingen inte
  att bekräfta (`WRONG_COMPANY`).
- `visa_fortnoxkoppling()`: status, namnet i Fortnox och när den bekräftades av vem.
- `ta_bort_fortnoxkoppling(anrop_id)` glömmer `TenantId`. Svaret säger att Emil också kan ta
  bort integrationen i Fortnox.
- Ett bolag i Fortnox kan bara vara kopplat till ett bolag i appen. Felet
  `ALREADY_CONNECTED` säger inte vilket.
- En läsare kan se kopplingen men inte ändra den.

### Klienten

- `FortnoxClient.get(path, params)` är den enda metoden. Det finns ingen metod och ingen
  genererad kod som skapar, ändrar eller tar bort.
- Transporten under klienten vägrar varje anrop som inte är `GET`, och varje anrop till en
  annan adress än `https://api.fortnox.se/3/`. Omdirigeringar följs inte.
- `auth.py` är det enda stället som gör `POST`, och bara till
  `https://apps.fortnox.se/oauth-v1/token`. Token lämnar aldrig paketet `fortnox`.
- En token hämtas med client credentials och bolagets `TenantId`, och finns bara i minnet.
  Den gäller ungefär en timme och hämtas på nytt vid behov. Inget behöver förnyas av Emil.
- `FORTNOX_CLIENT_ID` och `FORTNOX_CLIENT_SECRET` ligger i `.env` på servern. Saknas de
  startar appen ändå, och bara verktygen för Fortnox svarar att de saknas.
- Högst 25 anrop per 5 sekunder och bolag. Fler väntar i kö. Svarar Fortnox 429 väntar
  klienten och försöker igen, högst 3 gånger.
- Fel blir egna typer: `NOT_CONNECTED`, `CONSENT_REVOKED`, `LICENSE_MISSING`,
  `FORTNOX_UNAVAILABLE`. Texten säger vad Emil ska göra.
- Grinden kontrollerar att koden bara läser (`grund/byggloop`).

### Registrera appen

`drift/README.md` beskriver stegen i Fortnox utvecklarportal: skapa integrationen, slå på
servicekonto, ange `https://<adressen>/fortnox/klar` som omdirigering, välj de fyra
behörigheterna och lägg nycklarna i `.env`. Första bolaget är testbolaget AGABTEST.

## Utanför

- Att hämta bokföringen (`fortnox/hamtning`).
- Att fylla i bolagets uppgifter från Fortnox (`fortnox/bolagsuppgifter`).
- Att publicera integrationen för andra kunder hos Fortnox.
