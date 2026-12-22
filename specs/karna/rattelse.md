---
id: karna/rattelse
titel: Rättelse genom ny verifikation
status: byggd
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
- Lagregler: BFL 5 kap. 5 §: det ska anges när rättelsen gjordes och vem som gjorde
  den, och den som granskar den rättade posten ska lätt få kännedom om rättelsen.
- Oåterkalleligt: varje tillägg i journalen.
- Test: scenarierna plus egenskapstest: för slumpade journaler ger original plus
  fullständig rättelse samma saldon som att aldrig ha bokat.

## Gränssnitt

- `Journal` med `append(voucher) -> JournalEntry`, `corrections_of(id)`,
  `balances() -> dict[AccountNumber, Money]` och iteration i registreringsordning.
  Inga metoder för att ändra eller ta bort.
- `JournalEntry(id, voucher)`. Journalen sätter id:t i registreringsordning: "V1", "V2".
- `CorrectionDetails(reason, corrected_by, corrected_on, booking_date)`. Orsak och vem
  får inte vara tomma. `corrected_by` kommer från sessionen, aldrig från en LLM.
- `CorrectionVoucher` är en `Voucher` med `corrects=<originalets id>`, `kind`
  (`REVERSAL` eller `REPLACEMENT`), `corrected_by`, `corrected_on` och beskrivningen
  "Rättelse av <id>: <orsak>". Transaktionsdag, motpart och underlag följer originalet.
- `reverse(original: JournalEntry, details) -> CorrectionVoucher`: alla rader med
  ombytt debet och kredit.
- `correct(original, new_rows, details)` ger en omvändning plus en ny verifikation
  (`REPLACEMENT`). Obalanserade `new_rows` ger `ValueError`.
- `append` ger `ValueError` om originalet inte finns i journalen, om det redan har en
  rättelse av samma `kind`, eller om en `REPLACEMENT` kommer före omvändningen.

## Utanför

- Verifikationsnummer och serier (`data/schema`). Id:t här gäller bara i minnet.
- Låsta perioder: rättelse i en låst period hanteras i `karna/perioder`.
