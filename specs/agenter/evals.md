---
id: agenter/evals
titel: Eval-dataset ur SIE-historiken och evals i CI
status: utkast
beroenden: [fortnox/sie-avstamning]
äger:
  - evals/**
  - tests/evals/**
kontext: [docs/verifiering.md]
ensam: false
---

# Evals

## Mål

Märkt facit från Emils egna bokföringar: underlag in, förväntad kontering ut.
Mätt på exakt träff på konto, momskod och belopp. En promptändring eller ett
modellbyte som sänker träffsäkerheten under tröskeln stoppar merge.

## Checklista

- Vem: CI och kalibreringen av auto-godkännande.
- Test: noden är evalsviten.

## Öppna frågor

1. Inspect AI (rekommenderas) eller promptfoo?
2. Tröskel för merge? Rekommendation: ingen sänkning mot senaste `main`.
