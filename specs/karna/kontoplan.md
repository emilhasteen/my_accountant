---
id: karna/kontoplan
titel: Kontoplanen i kärnan
status: utkast
beroenden: [karna/konton, regelverk/bas]
äger:
  - src/my_accountant/ledger/chart.py
  - tests/ledger/test_chart.py
kontext: [regelverk/README.md]
ensam: true
---

# Kontoplanen i kärnan

## Mål

Kärnan läser BAS-datan och avvisar konton som inte finns i räkenskapsårets
kontoplan. Varje räkenskapsår pekar på en version.

## Checklista

- Vem: `karna/verifikation` via en kontroll som läggs till.
- Startar: när ett räkenskapsår skapas.
- Lagregler: inga.
- Oåterkalleligt: inget.
- Test: ett konto som saknas i kontoplanen ger `UNKNOWN_ACCOUNT`.

## Öppna frågor

1. Får tenants lägga till egna underkonton? A) ja, inom BAS-intervallet
   (rekommenderas), B) nej.
