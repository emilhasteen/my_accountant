---
id: fortnox/sie-avstamning
titel: SIE-import och avstämning av kopian mot Fortnox
status: utkast
beroenden: [fortnox/hamtning, karna/tillstandsmaskin]
äger:
  - src/my_accountant/fortnox/reconcile.py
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

Hämtningen läser redan SIE och kontrollerar varje fil mot dess egna utgående balanser
(`fortnox/hamtning`). Den här noden jämför med en fil som Emil själv har tagit ut.

## Öppna frågor

1. Vilket räkenskapsår och vilket bolag blir första facit efter AGABTEST?
2. Behövs noden fortfarande, när varje hämtning kontrolleras på öret? A) bara som ett prov
   per bolag när det kopplas (rekommenderas), B) efter varje hämtning.
