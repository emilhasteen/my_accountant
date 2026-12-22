---
id: karna/blankettregler
titel: Fältnycklar, regler och prövning av blankettkompetens
status: klar för bygg
beroenden: [karna/pengar, karna/konton, karna/perioder]
äger:
  - src/my_accountant/forms/__init__.py
  - src/my_accountant/forms/definition.py
  - src/my_accountant/forms/rules.py
  - tests/forms/test_definition.py
kontext: [docs/adr/0011-blankettkompetens-i-databasen.md, docs/ordlista.md]
ensam: false
---

# Blankettregler i kärnan

## Mål

Kärnan vet vad ett blankettfält är, vilka byggstenar en regel får bestå av och om en ny
definition håller. Varje fält har en unik nyckel, till exempel `ink2 1.1`. En ny blankett
är bara nya data i samma form, så INK1, NE och nya bilagor kräver ingen ny kod.

## Checklista

- Vem: `data/blankettarkiv` sparar definitionerna, `karna/blanketter` räknar med dem.
- Startar: ett förslag till definition ska prövas, eller en blankett fyllas i.
- Bolagsformer: anges per blankett, till exempel INK2 för AB och INK1 med NE för EF.
- Bokföringsmetod: berörs inte. Reglerna läser det färdiga bokslutet.
- Lagregler: varje definition anger sin källa. Lagen går före Skatteverkets broschyr.
- Oåterkalleligt: inget. Noden är ren kod utan I/O.
- Test: scenarierna plus egenskapstester (Hypothesis): `parse` och `str` av en nyckel är
  varandras motsatser, samma indata ger samma resultat och varje period hör till exakt
  ett slutdatumsintervall.

## Gränssnitt

### Nyckel och period

- `FieldKey(form, field)`: `parse("INK2 1.6 a")` ger `ink2 1.6a`. Delarna INK2R och INK2S
  delar prefixet `ink2`. Fält med bokstavskod skrivs `ne r1`, och fält utan nummer får ett
  namn: `ink2 övriga-upplysningar`.
- `TaxPeriod`: Skatteverkets period efter när beskattningsåret går ut. P1 är januari till
  april, P2 maj och juni, P3 juli och augusti, P4 september till december: `2025P4`.

### Definitionen

- `FormDefinition`: `code`, `name`, `company_forms`, `parts`, `deadline_rules` (id i
  `regelverk/frister.md`, INK2: `R-FRIST-10`), `index` (alla fält med nyckel och rubrik) och
  `verified_periods` med källa.
- `FieldDefinition`: `key`, `label`, `part`, `unit` (`SEK`, `KWH` eller `CHECK`), `boxes`
  (`PLUS`, `MINUS` eller båda), `valid_from`, `valid_to`, `guidance` (kort, egna ord),
  `source`, `rule`, `preprinted`, `questions`, `examples` och `sru` (får saknas, gissas aldrig).
- `TaxParameter`: `name`, `value` (`Decimal`), `unit`, giltighet och `source`.
- Giltighet kan anges som perioder eller som år då beskattningsåret går ut.

### Reglerna

- Värden: `Accounts` (kontointervall, undantag, ingående eller utgående saldo eller årets
  förändring), `Field` (ett annat fält, även på en annan blankett eller förra årets),
  `Parameter`, `Answer` (Emils svar, med namn), `YearMonths` (månader i beskattningsåret)
  och `Constant`.
- Räknesätt: `Sum`, `Difference`, `Product`, `Quotient`, `Min`, `Max` och `When` (jämförelse).
- Räknesätten får kombineras fritt och i flera led, till exempel
  `Quotient(Sum(Field("x 22"), Field("x 55")), Field("x 1"))`. `describe(rule)` skriver
  regeln med parenteser: `(x 22 + x 55) / x 1`, så att räkneordningen aldrig är oklar.
- `dependencies(key)` och `dependents(key)`: fälten som ett fält bygger på och fälten som
  bygger på det, i alla led och även på andra blanketter.
- Division med noll ger felet `DIVISION_BY_ZERO`, aldrig noll. Ska fältet då vara tomt
  eller noll står det i regeln med `When`.
- Beräkningen är exakt. Först det färdiga fältet görs om till hela kronor genom att
  öretalen faller bort. Fält som bygger på andra fält räknar med hela kronor.
- `evaluate(rule, inputs) -> FieldValue | list[FormError]`.

### Prövningen

- `check(definition, archive) -> list[FormError]`:

| Fel | När |
|---|---|
| `MISSING_SOURCE` | källa saknas |
| `UNKNOWN_FIELD` | regeln pekar på ett fält som inte finns i blankettens `index` |
| `UNKNOWN_PARAMETER` | parametern saknas för en period då fältet gäller |
| `CYCLE` | fält beror på varandra i en ring inom samma år |
| `OVERLAPPING_VALIDITY` | två definitioner av samma fält gäller samma period |
| `MISSING_EXAMPLE` | en regel som räknar saknar räkneexempel |
| `EXAMPLE_MISMATCH` | kärnan får ett annat svar än räkneexemplet |

- Ett fält får peka på ett fält som finns i `index` men ännu inte är definierat, så att
  arkivet kan byggas i valfri ordning. `gaps(form)` listar det som återstår.

## Utanför

- Lagringen (`data/blankettarkiv`), hela blanketten (`karna/blanketter`) och samtalet där
  kompetensen växer fram (`mcp/blankettkompetens`).
- SRU-filen och inlämningen.
