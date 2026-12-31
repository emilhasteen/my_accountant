---
id: karna/mallkontering
titel: Kontering ur en mall med fördelning på flera konton
status: klar för bygg
beroenden: [karna/pengar, karna/verifikation, karna/kontoplan, karna/moms]
äger:
  - src/my_accountant/ledger/extracted_source.py
  - src/my_accountant/ledger/template_posting.py
  - tests/ledger/test_template_posting.py
kontext: [regelverk/README.md, docs/ordlista.md]
ensam: false
---

# Kontering ur en mall

## Mål

Kärnan tar en malls rader och ett underlags belopp och räknar fram
verifikationsraderna: fördelningen på konton, momsen, öresavrundningen och det egna uttaget. Samma
indata ger alltid samma rader, på öret.

## Checklista

- Vem: `minne/bokforingsmallar` och agenten vid kontering.
- Startar: ett underlag har matchat en mall, eller Emil har gett en instruktion.
- Bolagsformer: AB och enskild firma. En rad för eget uttag underkänns i ett AB, där
  en privat kostnad är en fordran på ägaren eller en förmån och kräver Emils beslut.
- Bokföringsmetod: båda. Motkontot kommer från anroparen, aldrig från mallen.
- Lagregler:
  - Ingående moms dras bara av på den del som hör till den beskattade verksamheten.
    Kan delen inte fastställas får den uppskattas efter skälig grund
    (mervärdesskattelagen (2023:200) 13 kap. 6 och 29 §§).
  - Ingen moms dras av för stadigvarande bostad (13 kap. 26 §, undantag i 27 §). El till
    ett arbetsrum hemma bokförs då inklusive moms, även företagets andel.
  - Används en fastighet i rörelsen både för rörelsen och privat dras momsen av i
    proportion till användningen (13 kap. 13 och 14 §§).
- Oåterkalleligt: inget. Resultatet är ett utkast som `karna/verifikation` validerar.
  Det blir bokföring först när det är godkänt och Emil har läst in SIE-filen i Fortnox.
- Test: scenarierna plus egenskapstester (Hypothesis): radernas summa är exakt
  underlagets belopp, avdragen moms är aldrig större än underlagets moms, och en
  kreditfaktura ger samma rader som fakturan med debet och kredit omkastade.

## Gränssnitt

- `TemplateRow`: `account`, `amount_rule`, `vat_treatment`, `cost_center`, `text`.
- `amount_rule`:
  - `Share`: en andel i hundradels procent som heltal, till exempel 33 %. Andelen tas av
    varje del av underlaget för sig: kostnaden, momsen per momssats och öresavrundningen.
  - `Fixed`: ett belopp i öre inklusive moms. Kostnad och moms delas som på underlaget.
    Raden får ingen öresavrundning. Kräver en `Remainder`-rad.
  - `Remainder`: det som är kvar av varje del. Högst en rad.
- Utan `Remainder` ska andelarna bli exakt 100 %.
- `vat_treatment`:
  - `DEDUCTIBLE`: momsen bokförs på momskontot och öresavrundningen på 3740.
  - `NON_DEDUCTIBLE`: momsen ingår i kostnaden. Öresavrundningen bokförs på 3740.
  - `OWNER_WITHDRAWAL`: allt bokförs på radens konto, normalt 2013.
- `ExtractedSource`: ett tolkat underlag, samma typ för alla noder som konterar.
  `source_document_id`, `kind` (`SUPPLIER_INVOICE`, `RECEIPT`, `CARD_PURCHASE`),
  `counterparty`, `counterparty_org_number` och `reference` (kännetecken, till exempel
  anläggningsnummer), som får saknas, `event_date`, `description`, `amounts` (kostnad och
  moms per momskod), `rounding` (öresavrundning med tecken) och `total` (att betala).
  Delarna ska summera till `total`, annars avvisas underlaget.
- Momskoden kommer från underlaget, inte från mallen.
- `apply_template(rows, source: ExtractedSource, company_form, contra_account) -> VoucherDraft | list[TemplateError]`.
- Varje andel avrundas till hela ören, halva ören bort från noll, och `Remainder` tar
  skillnaden. Utan `Remainder` avrundas andelarna nedåt, och ören som är kvar går till
  raderna med störst rest, vid lika rest den första. Rader på noll ören utelämnas, och
  moms och öresavrundning från flera mallrader slås ihop till en rad per konto.
- Fel: `SHARES_NOT_100`, `MISSING_REMAINDER`, `EXCEEDS_TOTAL`,
  `OWNER_WITHDRAWAL_IN_AB`, `UNKNOWN_ACCOUNT`.

## Utanför

- Att välja mall (`minne/bokforingsmallar`).
- Omvänd skattskyldighet och utländsk valuta. Underlaget lämnas då till Emil.
- Fördelning mellan flera tenants.
- Mängder per faktura, till exempel kWh från en undermätare.
