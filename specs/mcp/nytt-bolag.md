---
id: mcp/nytt-bolag
titel: Skapa ett nytt bolag via Claude
status: klar för bygg
beroenden: [mcp/kalender-alla, mcp/onboarding, drift/server]
äger:
  - src/my_accountant/mcp/new_company.py
  - src/my_accountant/mcp/all_companies.py
  - src/my_accountant/api/login_service.py
  - src/my_accountant/api/config.py
  - migrations/versions/*_nytt_bolag.py
  - drift/compose.yaml
  - drift/exempel.env
  - drift/README.md
  - tests/api/test_login_service.py
  - tests/mcp/test_new_company.py
  - tests/mcp/test_all_companies.py
kontext:
  - docs/adr/0003-postgres-rls-per-tenant.md
  - docs/adr/0012-extern-inloggning.md
  - docs/adr/0016-anslutning-for-alla-bolags-kalendrar.md
  - docs/adr/0017-nya-bolag-skapas-fran-alla-bolag.md
  - specs/mcp/kalender-alla.md
  - specs/drift/server.md
ensam: true
---

# Nytt bolag

## Mål

Emil säger till Claude att ett bolag ska läggas till. Bolaget skapas, Emil blir ansvarig
och bolagets adress läggs in hos inloggningstjänsten. Svaret är adressen att klistra in
som en ny anslutning i Claude. I den nya anslutningen tar `mcp/onboarding` vid med
bolagets uppgifter, och därefter har bolaget en kalender. Inget görs på servern.

## Checklista

- Vem: bara den som är utpekad i serverns inställningar, från början Emil.
- Startar: ett verktygsanrop från anslutningen "Alla bolag".
- Bolagsformer: AB och enskild firma, samma beteende. Formen anges i onboardingen.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna.
- Oåterkalleligt: inget. Ett bolag som skapats av misstag är tomt och tas bort på servern.
- Test: scenarierna via MCP-klienten mot riktig Postgres och en låtsad inloggningstjänst.
  Invarianter: samma anrop ger ett enda bolag hur många gånger och hur samtidigt det än
  skickas, och inget anrop ger någon en roll i ett bolag som redan finns.

## Gränssnitt

- `skapa_bolag(namn, anrop_id)` finns i "Alla bolag" (ADR 0017). Det svarar med bolagets
  namn, adress och nästa steg: lägg till adressen under Customize > Connectors i Claude,
  logga in och börja med `visa_bolagsuppgifter`. Anslutningen läggs alltid till för hand,
  eftersom en server inte kan göra det i Claude.
- Verktyget tar inget tenant-id. Id:t räknas fram ur användaren och `anrop_id`, så att ett
  upprepat anrop ger samma bolag.
- Vem som får skapa bolag står i inställningen `FAR_SKAPA_BOLAG`, en lista med användar-id
  hos inloggningstjänsten. Är den tom får ingen. Andra får felet `NOT_ALLOWED`.
- Har användaren redan ett bolag med samma namn skapas inget, och svaret säger det.
- Rollen `app` får fortfarande inte skriva i `tenants` eller `members`. En funktion i
  databasen, ägd av databasens ägare, lägger in ett nytt bolag och dess första ansvariga i
  samma transaktion. Den kan inte ändra ett bolag som redan finns.
- Adressen läggs in hos inloggningstjänsten först och bolaget i databasen sedan. Går något
  fel säger svaret vad, och samma `anrop_id` fortsätter där det tog slut.
- Koden för inloggningstjänsten ligger i en egen fil bakom ett litet gränssnitt, så att
  tjänsten går att byta (ADR 0012). Hos Auth0 används Management API:
  - `POST /api/v2/resource-servers` med adressen som `identifier` och `signing_alg` `RS256`.
  - `POST /api/v2/client-grants` med `default_for` `third_party_clients`, `subject_type`
    `user` och adressen som `audience`. Utan den nekas Claude inloggning.
  - Finns någon av dem redan med rätt värden räknas steget som klart.
- Nyckeln är en maskin-till-maskin-app hos Auth0 med bara `create:resource_servers`,
  `create:client_grants` och motsvarande `read:`. Den ligger i `.env` på servern och når
  aldrig loggar, felsvar eller Claude. `create:client_grants` kan troligen användas för att
  ge nyckeln fler rättigheter, så den behandlas som full kontroll över inloggningen.
- Saknas nyckeln startar appen ändå, och bara `skapa_bolag` svarar med ett fel som säger
  vad som saknas. `drift/README.md` beskriver hur nyckeln skapas och byts.
- Är tjänstens gräns för antal API:er nådd skapas inget, och svaret säger det. Auth0:s
  gratisnivå tillåter 10. Varje bolag tar ett och "Alla bolag" ett.

## Utanför

- Att byta namn på, avsluta eller ta bort ett bolag.
- Att ge andra en roll. Det görs med `drift/admin roll`.
- Bolagets uppgifter (`mcp/onboarding`) och kopplingen till Fortnox (`fortnox/adapter`).
