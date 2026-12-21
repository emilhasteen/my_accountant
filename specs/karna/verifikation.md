---
id: karna/verifikation
titel: Verifikationer med dubbel bokföring
status: klar för bygg
beroenden: [karna/pengar, karna/konton]
äger:
  - src/my_accountant/ledger/voucher.py
  - tests/ledger/test_voucher.py
kontext: [regelverk/README.md, docs/ordlista.md, docs/verifiering.md]
ensam: false
---

# Verifikationer med dubbel bokföring

## Mål

En verifikation med rader i debet och kredit som kärnan bara accepterar om den
balanserar och har de uppgifter lagen kräver. Ett underkännande är ett
strukturerat fel som agenten kan rätta sig efter.

## Checklista

- Vem: kärnan, och agenten via förslag.
- Startar: när ett förslag ska bli en verifikation.
- Bolagsformer och bokföringsmetod: berörs inte i den här noden.
- Lagregler: BFL 5 kap. 7 § (verifikationens innehåll), dubbel bokföring.
- Oåterkalleligt: inget här. Bokföring i Fortnox ligger i `fortnox/outbox`.
- Test: scenarierna plus egenskapstest: för slumpade balanserade verifikationer är
  summan debet = kredit, och varje obalans ger felet `UNBALANCED` med differensen.

## Gränssnitt

- `VoucherRow(account: AccountNumber, debit: Money, credit: Money, text: str | None)`;
  exakt en av debet och kredit är större än noll.
- `Voucher` med `event_date`, `booking_date`, `description`, `counterparty`,
  `source_document_ids`, `rows`.
- `validate_voucher(draft) -> Voucher | list[VoucherError]`. Felkoder:
  `UNBALANCED` (med differens), `EMPTY`, `ONE_ROW`, `NEGATIVE_AMOUNT`,
  `MISSING_DESCRIPTION`, `MISSING_SOURCE`, `BOTH_DEBIT_AND_CREDIT`.
- Felen har ett svenskt meddelande, till exempel "obalans 12,50 kr".

## Utanför

- Verifikationsnummer och serier (kommer med `data/schema`).
- Låsta perioder (`karna/perioder`) och moms (`karna/moms`).
