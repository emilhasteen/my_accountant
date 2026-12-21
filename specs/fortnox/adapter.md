---
id: fortnox/adapter
titel: Fortnox-klient med OAuth per tenant och hastighetsbegränsning
status: utkast
beroenden: [api/grund]
äger:
  - src/my_accountant/fortnox/client.py
  - src/my_accountant/fortnox/auth.py
  - src/my_accountant/fortnox/ratelimit.py
  - src/my_accountant/fortnox/models.py
  - tests/fortnox/test_client.py
  - tests/fortnox/cassettes/**
kontext: [docs/adr/0001-fortnox-legal-huvudbok.md, docs/arkitektur.md]
ensam: false
---

# Fortnox-adaptern

## Mål

En klient genererad från Fortnox OpenAPI-spec, bakom ett antikorruptionslager så
att kärnan bara ser sina egna typer. OAuth per tenant och en token bucket per
tenant (25 anrop per 5 sekunder).

## Checklista

- Vem: outbox-workern, SIE-importen och avstämningen.
- Lagregler: inga egna.
- Oåterkalleligt: att skapa en verifikation i Fortnox. Det sker bara från outboxen.
- Test: inspelade kontrakt med vcrpy; HTTP 429 ger köning, inte fel.

## Öppna frågor

1. Service account med client credentials (rekommenderas) eller authorization code
   med roterande refresh-token?
2. Registreras appen i Fortnox utvecklarportal nu? Beror på antal tenants första året.
