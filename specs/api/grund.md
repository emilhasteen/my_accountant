---
id: api/grund
titel: API med inloggning, roller och idempotensnycklar
status: klar för bygg
beroenden: [data/schema]
äger:
  - src/my_accountant/api/**
  - migrations/versions/*_api.py
  - tests/api/**
kontext: [docs/arkitektur.md, docs/adr/0003-postgres-rls-per-tenant.md, docs/adr/0012-extern-inloggning.md]
ensam: true
---

# API-grunden

## Mål

Ett FastAPI-API som vet vem som anropar och för vilket bolag, och där ett skrivande
anrop som skickas två gånger bara utförs en gång. Resten av API:t och MCP-servern
bygger på det och behöver aldrig själva kontrollera inloggning, roll eller bolag.

## Checklista

- Vem: MCP-servern, senare agentgraferna.
- Startar: ett HTTP-anrop.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna.
- Oåterkalleligt: inget. Bokföring i Fortnox går via `fortnox/outbox`.
- Test: scenarierna med tokens som testet signerar med en egen nyckel, och Schemathesis
  mot OpenAPI-specen: inget anrop ger 500. Invariant: hur många gånger och hur
  samtidigt samma skrivande anrop än skickas finns resultatet en gång.

## Gränssnitt

### Adress och bolag

- Allt som rör ett bolag ligger under `/bolag/{tenant_id}/`. Emil väljer bolag när han
  lägger till anslutningen i Claude. Inget verktyg tar tenant som parameter.
- `current_member(...)` är det beroende som varje endpoint använder. Det ger `Member`:
  `tenant_id`, `tenant_name`, `subject` (användarens id hos inloggningstjänsten) och `role`.
- `tenant_connection(...)` ger en databasanslutning i en `tenant_session` för bolaget.
  Ett anrop är en transaktion: blir svaret ett fel sparas inget.
- API:t loggar in i databasen med rollen `app` och startar inte som ägare eller med en roll
  som kringgår RLS. En `GET` körs i en transaktion som inte kan skriva.
- Endpoints för ett bolag skapas med `tenant_router(...)`. En endpoint utan dess
  kontroller hindrar starten. En MCP-server som monteras in måste göra samma kontroller.
- `GET /halsa` svarar utan inloggning och säger bara att API:t är igång.
- `GET /bolag/{tenant_id}/api/mig` svarar med bolagets namn och användarens roll.

### Inloggning

- Varje anrop har en access-token (JWT) från inloggningstjänsten. API:t kontrollerar
  signaturen mot tjänstens publicerade nycklar, utfärdaren, giltighetstiden (högst 60
  sekunders klockskillnad) och att mottagaren (`aud`) är just det här bolagets adress,
  `{bas}/bolag/{tenant_id}/mcp`. Bara `RS256` och `ES256` godtas.
- En token för ett bolag fungerar därför inte för ett annat, även om användaren har en
  roll i båda.
- Saknad eller ogiltig token ger 401 med `WWW-Authenticate: Bearer resource_metadata="…"`.
  Metadatan (RFC 9728) finns på
  `/.well-known/oauth-protected-resource/bolag/{tenant_id}/mcp`, utan inloggning, och
  anger adressen och inloggningstjänsten. Den ser likadan ut om bolaget inte finns.
- Ligger inloggningstjänsten nere används de senast hämtade nycklarna i högst ett dygn. Går
  en token inte att kontrollera utan tjänsten blir svaret 503 med felet
  `LOGIN_UNAVAILABLE`.
- Utfärdare, nyckeladress och API:ts basadress är konfiguration. Saknas något startar
  API:t inte. Det finns inget läge utan inloggning.
- Tokens skrivs aldrig i loggar, felsvar eller databasen, och skickas aldrig vidare.

### Roller

- Tabellen `members` skapas med `tenant_table`: `issuer`, `subject`, `role`. `app` får bara
  läsa den.
- `READER` (läsare, till exempel en revisor) får läsa. `MANAGER` (ansvarig) får också
  skriva och godkänna. Rollen läses vid varje anrop, så en borttagen roll gäller direkt.
- Utan roll i bolaget blir svaret 403 med felet `NOT_A_MEMBER`, likadant om bolaget inte
  finns. Svaret visar användarens eget `subject`, så att rollen kan läggas in.
- En läsare som försöker skriva får 403 med felet `READ_ONLY`.
- `python -m my_accountant.api.members add|remove` lägger in och tar bort roller. Det
  körs av den som driver databasen, inte via API:t.

### Idempotens

- `POST`, `PUT`, `PATCH` och `DELETE` kräver `Idempotency-Key`. Saknas den blir det 400
  med felet `IDEMPOTENCY_KEY_MISSING`.
- Nyckeln gäller per bolag och användare. Svaret sparas i samma transaktion som ändringen.
- Samma nyckel med samma anrop ger det sparade svaret. Med ett annat innehåll, en annan
  metod eller en annan adress blir det 422 med felet `IDEMPOTENCY_KEY_REUSED`.
- Kommer samma anrop två gånger samtidigt väntar det andra på det första.
- Ett anrop som slutar i ett fel sparar inget svar och kan göras om med samma nyckel.
- Inloggning och roll kontrolleras innan ett sparat svar lämnas ut.

### Fel

- Fel är `application/problem+json` (RFC 9457) med `code` för kod och `detail` på svenska.
- Kärnans fel (`ValueError` med koder, som `InvalidDrafts`) blir 422 med alla fel i
  `errors`. Det som inte finns blir 404.
- Ett oväntat fel blir 500 utan tekniska detaljer, med ett id som finns i loggen.

## Utanför

- MCP-verktygen (`mcp/lasverktyg` och framåt).
- Val av och avtal med en inloggningstjänst. Koden fungerar med alla som följer ADR 0012.
- Att bjuda in användare via Claude.
- Gränser för antal anrop, drift och certifikat.
