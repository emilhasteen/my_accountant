---
id: karna/verifikation
titel: Verifikationer med dubbel bokföring
status: byggd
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
- Lagregler: BFL 5 kap. 7 § (verifikationens innehåll, bland annat motpart), 5 kap. 8 §
  (en uppgift får utelämnas om den är svår att ta med och det är förenligt med god
  redovisningssed), dubbel bokföring.
- Oåterkalleligt: inget här. Exporten till Fortnox ligger i `fortnox/sie-export`.
- Test: scenarierna plus egenskapstest: för slumpade balanserade verifikationer är
  summan debet = kredit, och varje obalans ger felet `UNBALANCED` med differensen.

## Gränssnitt

- `VoucherRow(account: AccountNumber, debit: Money, credit: Money, text: str | None)`;
  exakt en av debet och kredit är större än noll.
- `VoucherDraft` och `Voucher` med `event_date`, `booking_date`, `description`,
  `counterparty`, `counterparty_omitted_reason`, `source_document_ids`, `rows`. Ett
  utkast får vara fel; en `Voucher` som inte är giltig går inte att skapa.
- `counterparty` krävs. Saknas motpart, till exempel vid en avskrivning, anges skälet i
  `counterparty_omitted_reason`. Kärnan kontrollerar att skälet finns, inte om det håller.
- `validate_voucher(draft: VoucherDraft) -> Voucher | list[VoucherError]`. Alla fel
  returneras på en gång. Felkoder: `UNBALANCED` (med differensen debet minus kredit),
  `EMPTY`, `ONE_ROW`, `NEGATIVE_AMOUNT`, `ZERO_ROW` (rad utan belopp),
  `BOTH_DEBIT_AND_CREDIT`, `MISSING_DESCRIPTION`, `MISSING_COUNTERPARTY`,
  `MISSING_SOURCE` (inget underlag, eller ett underlag med tomt id).
- Felen har ett svenskt meddelande, till exempel "obalans 12,50 kr".

## Utanför

- Verifikationsnummer och serier (kommer med `data/schema`).
- Låsta perioder (`karna/perioder`) och moms (`karna/moms`).
