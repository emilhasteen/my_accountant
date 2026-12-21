---
id: karna/moms
titel: Momsberäkning och momskoder
status: utkast
beroenden: [regelverk/moms, karna/verifikation, karna/regelmotor]
äger:
  - src/my_accountant/ledger/vat.py
  - tests/ledger/test_vat.py
kontext: [regelverk/README.md]
ensam: false
---

# Moms i kärnan

## Mål

Kärnan räknar ut och kontrollerar moms per verifikation, så att agenten aldrig
räknar moms själv. Ett momskonto utan momsunderlag ger ett strukturerat fel.

## Checklista

- Vem: kärnan, momsrapporten och `mcp/bokfor-som-verifikation`.
- Startar: vid varje validering av en verifikation med momskonto.
- Bolagsformer: båda.
- Bokföringsmetod: kontantmetoden redovisar moms vid betalning.
- Lagregler: se `regelverk/moms.md`.
- Oåterkalleligt: inget.
- Test: egenskapstest: moms + netto = brutto på öret, för varje sats.

## Öppna frågor

1. Väntar på svaren i `regelverk/moms`.
2. Avrundning av moms per rad eller per verifikation? Att verifiera mot Fortnox
   och skriv svaret i en ADR.
