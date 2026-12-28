---
id: mcp/nytt-bolag
titel: Skapa ett nytt bolag via Claude
status: utkast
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
  - tests/mcp/test_new_company.py
  - tests/mcp/test_all_companies.py
kontext:
  - docs/adr/0003-postgres-rls-per-tenant.md
  - docs/adr/0012-extern-inloggning.md
  - docs/adr/0016-anslutning-for-alla-bolags-kalendrar.md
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

- `skapa_bolag(namn, anrop_id)` svarar med bolagets namn, adress och nästa steg: lägg till
  adressen under Customize > Connectors i Claude, logga in och börja med
  `visa_bolagsuppgifter`. Anslutningen läggs alltid till för hand, eftersom en server inte
  kan göra det i Claude.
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
  tjänsten går att byta (ADR 0012). För Auth0 skapas ett API (RS256) och en
  standardbehörighet för tredjepartsappar med `subject_type` `user`.

## Utanför

- Att byta namn på, avsluta eller ta bort ett bolag.
- Att ge andra en roll. Det görs med `drift/admin roll`.
- Bolagets uppgifter (`mcp/onboarding`) och kopplingen till Fortnox (`fortnox/adapter`).

## Öppna frågor

1. Var ska verktyget finnas?
   A) i "Alla bolag" (rekommenderas: ingen extra anslutning). ADR 0016 säger att den bara
   når kalendern, så en ny ADR behövs, och scenariot om vad som går att skriva i
   `mcp/kalender-alla` ändras.
   B) i en egen anslutning, som bara är på när ett bolag ska skapas.
2. Hur läggs adressen in hos Auth0?
   A) av appen (rekommenderas). Nyckeln behöver `create:resource_servers` och
   `create:client_grants`. Den senare kan troligen användas för att ge nyckeln fler
   rättigheter, så den ska behandlas som full kontroll över inloggningstjänsten.
   B) för hand. Svaret visar vad som ska fyllas i, och ingen nyckel behövs.

Att verifiera: Auth0:s gratisnivå tillåter 10 API:er. Varje bolag tar ett, och "Alla
bolag" ett. Räknas Auth0:s eget Management API med ryms 8 bolag, annars 9.
