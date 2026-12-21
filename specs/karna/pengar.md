---
id: karna/pengar
titel: Belopp som heltal i öre
status: klar för bygg
beroenden: []
äger:
  - src/my_accountant/__init__.py
  - src/my_accountant/ledger/__init__.py
  - src/my_accountant/ledger/money.py
  - tests/ledger/test_money.py
kontext: [docs/ordlista.md, docs/verifiering.md]
ensam: false
---

# Belopp som heltal i öre

## Mål

En värdetyp `Money` som håller belopp i SEK som heltal i öre. Den är grunden för
allt annat i kärnan, så att ingen kod någonsin räknar med `float`.

## Checklista

- Vem: all kod i kärnan.
- Startar: används överallt där ett belopp finns.
- Bolagsformer och bokföringsmetod: berörs inte.
- Lagregler: inga.
- Oåterkalleligt: inget.
- Test: scenarierna plus egenskapstester (Hypothesis): addition är associativ och
  kommutativ, `a + (-a) == 0`, avrundning ger alltid heltal i öre.

## Gränssnitt

- `Money(ore: int)`, oföränderlig, jämförbar, `+`, `-`, unärt `-`, `sum()`.
- `Money.parse("12,50")` och `Money.from_decimal(Decimal)`. Avrundning: halva
  öre avrundas bort från noll, och avrundningsregeln är ett namngivet argument.
- `float` som indata ger `TypeError`.
- `str(Money)` ger svensk form: `"1 234,50"`.
- Bara SEK. Valuta kommer i en egen nod när den behövs.

## Utanför

- Valutakurser och utländsk valuta.
