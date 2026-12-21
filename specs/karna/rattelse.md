---
id: karna/rattelse
titel: Rättelse genom ny verifikation
status: klar för bygg
beroenden: [karna/verifikation]
äger:
  - src/my_accountant/ledger/correction.py
  - src/my_accountant/ledger/journal.py
  - tests/ledger/test_correction.py
  - tests/ledger/test_journal.py
kontext: [regelverk/README.md, docs/verifiering.md]
ensam: false
---

# Rättelse genom ny verifikation

## Mål

En journal i minnet som bara kan växa, och rättelser som nya verifikationer som
pekar på originalet. Ingen verifikation ändras eller tas bort.

## Checklista

- Vem: kärnan; senare databasen som har samma regel (`data/schema`).
- Startar: när en bokförd verifikation visar sig vara fel.
- Bolagsformer och bokföringsmetod: berörs inte.
- Lagregler: BFL 5 kap. 5 §: rättelse med ny verifikation, det ursprungliga ska framgå.
- Oåterkalleligt: varje tillägg i journalen.
- Test: scenarierna plus egenskapstest: för slumpade journaler ger original plus
  fullständig rättelse samma saldon som att aldrig ha bokat.

## Gränssnitt

- `Journal` med `append(voucher)`, `balances() -> dict[AccountNumber, Money]`,
  iteration i registreringsordning. Inga metoder för att ändra eller ta bort.
- `reverse(original) -> CorrectionVoucher`: alla rader med ombytt debet och kredit,
  `corrects=<originalets id>` och beskrivningen "Rättelse av <id>: <orsak>".
- `correct(original, new_rows, reason)` ger en omvändning plus en ny verifikation.

## Utanför

- Låsta perioder: rättelse i en låst period hanteras i `karna/perioder`.
