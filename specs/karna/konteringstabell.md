---
id: karna/konteringstabell
titel: Konteringen som en tabell att visa i chatten
status: klar för bygg
beroenden: [karna/verifikation, karna/konton, karna/pengar]
äger:
  - src/my_accountant/ledger/posting_table.py
  - tests/ledger/test_posting_table.py
kontext:
  - docs/adr/0020-filen-och-konteringen-ar-allt-appen-lamnar.md
  - docs/ordlista.md
ensam: false
---

# Konteringstabellen

## Mål

Kärnan gör om en verifikation till den tabell som Emil ser i chatten, när han ska godkänna
och när SIE-filen skapas (ADR 0020). Då räknar ingen LLM fram eller skriver av belopp.

## Checklista

- Vem: `mcp/forslagsverktyg` före godkännandet och `fortnox/sie-export` med filen.
- Startar: ett funktionsanrop. Ren funktion utan I/O.
- Bolagsformer och bokföringsmetod: samma för alla.
- Lagregler: BFL 5 kap. 7 § (verifikationens innehåll).
- Oåterkalleligt: inget.
- Test: scenarierna plus egenskapstest: för slumpade verifikationer har tabellen samma
  rader i samma ordning, och summan debet = summan kredit = verifikationens.

## Gränssnitt

- `posting_table(voucher, account_names) -> PostingTable`: bokföringsdag, text, rader och
  summor. Varje rad har konto, kontonamn, debet och kredit.
- `account_names` är konto till namn. Saknas ett namn är det `None` i raden, aldrig gissat.
- Beloppen är `Money`. Den sida av raden som inte används är tom, inte noll.

## Utanför

- Att hämta kontonamnen ur kopian och att visa tabellen i Claude. Det gör noderna som
  använder den.
