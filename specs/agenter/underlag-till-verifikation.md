---
id: agenter/underlag-till-verifikation
titel: Första agentgrafen: underlag till verifikation
status: utkast
beroenden: [mcp/forslagsverktyg, minne/bokforingsmallar, minne/liknande-verifikationer, agenter/evals]
äger:
  - src/my_accountant/agents/voucher_graph/**
  - tests/agents/voucher_graph/**
kontext: [docs/arkitektur.md, docs/verifiering.md]
ensam: false
---

# Underlag till verifikation

## Mål

Nytt underlag i inkorgen → extraktion i karantän → kontering → kärnan validerar
(med strukturerade fel tillbaka, högst några varv) → förslag med konteringen i chatten →
Emils godkännande → kön för SIE-export. Emil läser själv in filen i Fortnox (ADR 0020). Klar när evals visar mätt träffsäkerhet och grafen körts i skuggläge en
månad.

## Checklista

- Vem: Emil, via inkorgen.
- Oåterkalleligt: inget i appen. Export till SIE ligger sist, bakom godkännande.
- Test: evals mot facit ur SIE-historiken; adversariella underlag ska flaggas.

## Öppna frågor

1. Var kommer underlagen in? A) en e-postadress per tenant, B) uppladdning via
   MCP (rekommenderas först), C) Fortnox inkorg.
