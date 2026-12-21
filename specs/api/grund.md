---
id: api/grund
titel: FastAPI med idempotensnycklar
status: utkast
beroenden: [data/schema]
äger:
  - src/my_accountant/api/**
  - tests/api/**
kontext: [docs/arkitektur.md, docs/adr/0002-python-fastapi-mcp-langgraph.md]
ensam: false
---

# API-grunden

## Mål

Ett FastAPI-API där varje skrivande anrop kräver en idempotensnyckel och tenant
kommer från den autentiserade sessionen. Schemathesis hittar inga 500-fel och
ingen halv bokföring.

## Checklista

- Vem: MCP-servern och agentgraferna.
- Lagregler: inga egna.
- Oåterkalleligt: inget här; bokföring i Fortnox sker via outbox.
- Test: Schemathesis mot OpenAPI-specen; samma idempotensnyckel två gånger ger
  samma svar och en verifikation.

## Öppna frågor

1. Autentisering: A) OAuth2 via en extern leverantör (rekommenderas), B) egna
   API-nycklar per användare i början.
