---
id: karna/perioder
titel: Räkenskapsår, perioder och låsning
status: utkast
beroenden: [karna/rattelse]
äger:
  - src/my_accountant/ledger/periods.py
  - tests/ledger/test_periods.py
kontext: [regelverk/README.md, docs/ordlista.md]
ensam: false
---

# Räkenskapsår, perioder och låsning

## Mål

Varje verifikation hör till ett räkenskapsår och en period. En låst period tar inte
emot nya verifikationer; en rättelse av något i en låst period bokförs i en öppen.

## Checklista

- Vem: kärnan; periodbokslutet låser.
- Startar: när ett räkenskapsår öppnas och vid varje bokföring.
- Bolagsformer: enskild firma har kalenderår. AB kan ha brutet räkenskapsår.
- Bokföringsmetod: lagras per räkenskapsår men används i `karna/bokforingsmetod`.
- Lagregler: BFL 3 kap. (räkenskapsår). Att verifiera: regler för förlängt eller
  förkortat första räkenskapsår.
- Oåterkalleligt: låsning av period och år.
- Test: invariant: en låst period ändrar aldrig saldo.

## Öppna frågor

1. Brutet räkenskapsår för AB från början? A) ja (rekommenderas, billigt nu),
   B) bara kalenderår i första versionen.
2. Periodlängd: A) alltid månad, med kvartal som summering (rekommenderas),
   B) månad eller kvartal per tenant.
3. Kan en låst period låsas upp? A) aldrig (rekommenderas), B) bara av Emil, med
   spår i revisionsloggen.
