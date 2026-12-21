---
id: karna/konton
titel: Kontonummer och kontoklasser
status: klar för bygg
beroenden: []
äger:
  - src/my_accountant/ledger/accounts.py
  - tests/ledger/test_accounts.py
kontext: [docs/ordlista.md]
ensam: false
---

# Kontonummer och kontoklasser

## Mål

En värdetyp för kontonummer enligt BAS struktur: fyra siffror, där första siffran
är kontoklassen. Kärnan kan då avvisa omöjliga konton innan kontoplanen som data
finns (`karna/kontoplan`).

## Checklista

- Vem: `karna/verifikation` och senare `karna/kontoplan`.
- Startar: varje gång ett konto anges.
- Bolagsformer och bokföringsmetod: berörs inte här.
- Lagregler: inga. BAS är branschpraxis.
- Oåterkalleligt: inget.
- Test: scenarierna plus egenskapstest: varje heltal 1000–8999 ger ett konto
  med rätt klass, allt annat avvisas.

## Gränssnitt

- `AccountNumber(value: int)`, oföränderlig, `AccountNumber.parse("1930")`.
- `AccountClass` med klasserna 1–8 och svenska namn (1 Tillgångar, 2 Eget kapital
  och skulder, 3 Rörelsens inkomster, 4–7 Kostnader, 8 Finansiella poster m.m.).
- `is_balance_sheet()` för klass 1–2, `is_income_statement()` för 3–8.

## Utanför

- Kontonamn och vilka konton som finns. Det kommer från `regelverk/bas`.
