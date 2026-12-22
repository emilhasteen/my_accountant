---
id: karna/mallkontering
titel: Kontering ur en mall med fördelning på flera konton
status: utkast
beroenden: [karna/pengar, karna/verifikation, karna/kontoplan, karna/moms]
äger:
  - src/my_accountant/ledger/template_posting.py
  - tests/ledger/test_template_posting.py
kontext: [regelverk/README.md, docs/ordlista.md]
ensam: false
---

# Kontering ur en mall

## Mål

Kärnan tar en malls rader och ett underlags belopp och räknar fram
verifikationsraderna: fördelningen på konton, momsen och det egna uttaget. Samma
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
  - Att verifiera: kontot för eget uttag (2013) mot `regelverk/bas`.
- Oåterkalleligt: inget. Resultatet är ett utkast som `karna/verifikation` validerar.
  Det blir bokföring först när det är godkänt och bokfört i Fortnox.
- Test: scenarierna plus egenskapstester (Hypothesis): radernas summa är exakt
  underlagets belopp, avdragen moms är aldrig större än underlagets moms, och en
  kreditfaktura ger samma rader som fakturan med debet och kredit omkastade.

## Gränssnitt

- `TemplateRow`: `account`, `amount_rule`, `vat_treatment`, `cost_center`, `text`.
- `amount_rule`: `Share` (hundradels procent som heltal), `Fixed` (belopp i öre,
  inklusive moms) eller `Remainder` (resten, högst en rad). Utan `Remainder` ska
  andelarna bli exakt 100 %.
- `vat_treatment`: `DEDUCTIBLE`, `NON_DEDUCTIBLE` eller `OWNER_WITHDRAWAL`. De två
  senare bokförs inklusive moms. Momskoden kommer från underlaget, inte från mallen.
- `apply_template(rows, source, company_form, contra_account) -> VoucherDraft | list[TemplateError]`.
- Belopp och moms fördelas var för sig. Ören som blir över går till raderna med störst
  rest, vid lika rest den första raden.
- Fel: `SHARES_NOT_100`, `FIXED_EXCEEDS_TOTAL`, `OWNER_WITHDRAWAL_IN_AB`,
  `UNKNOWN_ACCOUNT`.

## Utanför

- Att välja mall (`minne/bokforingsmallar`).
- Omvänd skattskyldighet och utländsk valuta. Underlaget lämnas då till Emil.
- Fördelning mellan flera tenants.

## Öppna frågor

1. Vilka sätt att fördela behövs?
   A) procent, fast belopp och "resten" (rekommenderas), B) bara procent,
   C) A plus en uppgift som anges per faktura, till exempel kWh från en undermätare.
