---
id: fortnox/sie-avstamning
titel: SIE-import och avstämning av kopian mot Fortnox
status: utkast
beroenden: [fortnox/hamtning, karna/tillstandsmaskin]
äger:
  - src/my_accountant/fortnox/sie.py
  - src/my_accountant/fortnox/reconcile.py
  - tests/fortnox/test_sie.py
  - tests/fortnox/test_reconcile.py
kontext: [docs/verifiering.md]
ensam: false
---

# SIE-import och avstämning

## Mål

Ett helt år från Emils eget bolag importeras från SIE och stämmer på öret mot
Fortnox. Samma jämförelse körs efter varje hämtning, som bara
sker på Emils begäran; avvikelse ger larm och
spärr av automatisk bokföring för den tenanten.

## Checklista

- Vem: differentialtestet och varje hämtning som Emil ber om.
- Oåterkalleligt: inget; spärren hävs av Emil.
- Test: balans- och resultaträkning jämförs på öret.

## Öppna frågor

1. Vilket räkenskapsår och vilket bolag blir första facit?
