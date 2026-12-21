---
id: karna/tillstandsmaskin
titel: Tillståndsmaskintest över hela kärnan
status: utkast
beroenden: [karna/bokforingsmetod, karna/moms, karna/kontoplan]
äger:
  - tests/ledger/test_state_machine.py
kontext: [docs/verifiering.md]
ensam: false
---

# Tillståndsmaskintest

## Mål

Ett Hypothesis `RuleBasedStateMachine` kör slumpade sekvenser av öppna år,
bokföra, rätta, stänga period, byta metod och bokslut, och kontrollerar alla
invarianter i `docs/verifiering.md` efter varje steg.

## Checklista

- Vem: CI.
- Test: noden är själva testet. Den är klar när den körs i grinden och
  mutationspoängen i `ledger/` och `rules/` är minst 90 %.

## Öppna frågor

1. Antal exempel i CI kontra nattligt? Rekommendation: 200 i CI, 10 000 nattligt.
