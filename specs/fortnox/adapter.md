---
id: fortnox/adapter
titel: Läsande Fortnox-klient med OAuth per tenant och hastighetsbegränsning
status: utkast
beroenden: [api/grund]
äger:
  - src/my_accountant/fortnox/client.py
  - src/my_accountant/fortnox/auth.py
  - src/my_accountant/fortnox/ratelimit.py
  - src/my_accountant/fortnox/models.py
  - tests/fortnox/test_client.py
  - tests/fortnox/cassettes/**
kontext: [docs/adr/0009-fortnox-ar-master.md, docs/adr/0018-appen-skriver-aldrig-till-fortnox.md, docs/arkitektur.md]
ensam: false
---

# Fortnox-adaptern

## Mål

En klient som bara kan läsa från Fortnox (ADR 0018), med typer genererade från Fortnox
OpenAPI-spec, bakom ett antikorruptionslager så
att kärnan bara ser sina egna typer. OAuth per tenant och en token bucket per
tenant (25 anrop per 5 sekunder).

## Checklista

- Vem: hämtningen, SIE-importen och avstämningen.
- Lagregler: inga egna.
- Oåterkalleligt: inget. Klienten kan inte ändra något i Fortnox.
- Test: inspelade kontrakt med vcrpy; HTTP 429 ger köning, inte fel. Ett låtsat Fortnox
  tar emot allt som skickas, och inget annat än `GET` når dess API.

## Bara läsning

- Klienten har en enda metod för anrop, och den gör `GET`. Inga genererade metoder som
  skapar, ändrar eller tar bort finns i koden.
- Transporten under klienten vägrar varje anrop som inte är `GET`, och varje anrop till en
  annan adress än `https://api.fortnox.se/3/`. Omdirigeringar följs inte.
- `auth.py` är det enda stället som gör `POST`, och bara till
  `https://apps.fortnox.se/oauth-v1/`. Token lämnar aldrig paketet `fortnox`.
- Fortnox kan inte ge en behörighet som bara läser. Appen ber därför om så få behörigheter
  som möjligt.
- Grinden kontrollerar koden (`grund/byggloop`).

## Öppna frågor

1. Service account med client credentials (rekommenderas) eller authorization code
   med roterande refresh-token?
2. Registreras appen i Fortnox utvecklarportal nu? Beror på antal tenants första året.
