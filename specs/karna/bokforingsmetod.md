---
id: karna/bokforingsmetod
titel: Kontantmetod och faktureringsmetod
status: utkast
beroenden: [karna/perioder, karna/regelmotor]
äger:
  - src/my_accountant/ledger/method.py
  - tests/ledger/test_method.py
kontext: [regelverk/README.md]
ensam: false
---

# Kontantmetod och faktureringsmetod

## Mål

Bokföringsmetoden är en egenskap per räkenskapsår. Med kontantmetoden bokförs
obetalda fordringar och skulder vid räkenskapsårets slut.

## Checklista

- Vem: kärnan och årsbokslutsgrafen.
- Startar: när räkenskapsåret öppnas (val av metod) och vid årets slut (uppbokning).
- Bolagsformer: båda.
- Lagregler: BFL 5 kap. 2 § tredje stycket; gränsen 3 mnkr är en regelparameter.
- Oåterkalleligt: låsning av året efter uppbokning.
- Test: invariant: kontantmetodens bokslut lämnar inga obetalda poster obokade.

## Öppna frågor

1. Hur hanteras ett bolag som passerar 3 mnkr? A) varning och förslag om byte till
   nästa räkenskapsår (rekommenderas), B) bara varning.
