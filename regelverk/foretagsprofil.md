# Företagsprofilen: mall

Vilka uppgifter appen behöver om varje bolag, och vad de styr. Mallen är gemensam och
innehåller aldrig uppgifter om ett bolag. Den ifyllda profilen ligger i databasen, och varje
ändring godkänns av Emil.

AB är aktiebolag och EF enskild firma. Reglerna står i [frister.md](frister.md) (R-FRIST)
och [bokforingslagen.md](bokforingslagen.md) (R-BFL).

- Ett fält med `Ändras över tiden: ja` har ett startdatum för varje värde, så att äldre
  perioder inte räknas om när något ändras. Bolagsform och organisationsnummer ändras
  aldrig. Bransch och om bolaget får ändras, men har bara ett nuvarande värde.
- Saknas ett obligatoriskt värde frågar Claude. Inget värde antas.
- Organisationsnumret får läggas in senare, eftersom ingen frist behöver det. En enskild
  firmas nummer är ett personnummer: Claude frågar aldrig efter det, utan Emil lägger in det
  på servern med `./admin nummer`.
- Räkenskapsåren hämtas från Fortnox och står inte här. Årets sista månad behövs för år som
  ännu inte finns i Fortnox.
- Konteringsregler och vanliga leverantörer står inte här. De är bokföringsmallar.

## Bolaget

### Bolagsform
Kod: company_form
Typ: kod (AB, EF)
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: nej
Styr: R-BFL-02, R-BFL-07, R-FRIST-04, R-FRIST-05, R-FRIST-10, R-FRIST-11, R-FRIST-12, R-FRIST-13, R-FRIST-14, vilka blanketter som gäller
Fråga: Är det ett aktiebolag eller en enskild firma?

### Organisationsnummer
Kod: organisation_number
Typ: text (för EF ett personnummer)
Gäller: AB, EF
Obligatoriskt: nej
Ändras över tiden: nej
Styr: huvudet på deklarationsblanketterna
Fråga: Vilket organisationsnummer har aktiebolaget?

### Räkenskapsårets sista månad
Kod: year_end_month
Typ: tal (1–12), för EF alltid 12
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-BFL-02, R-BFL-03, R-FRIST-04, R-FRIST-05, R-FRIST-06, R-FRIST-09, R-FRIST-10, R-FRIST-11, R-FRIST-12, R-FRIST-13, R-FRIST-14
Fråga: Vilken månad slutar räkenskapsåret?

## Bokföringen

### Bokföringsmetod
Kod: accounting_method
Typ: kod (CASH, ACCRUAL)
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-BFL-02, R-BFL-03
Fråga: Bokförs fakturor när de betalas (kontantmetoden, CASH) eller när de kommer in och skickas (faktureringsmetoden, ACCRUAL)?

### Momsperiod
Kod: vat_period
Typ: kod (MONTH, QUARTER, YEAR, NONE)
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-FRIST-01, R-FRIST-02, R-FRIST-03, R-FRIST-04, R-FRIST-05, R-FRIST-06
Fråga: Redovisar bolaget moms varje månad, kvartal eller år, eller är det inte momsregistrerat?

### Senareläggning av bokföringen
Kod: booking_deferral
Typ: kod (NONE, MONTH, QUARTER, YEAR)
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-BFL-02
Fråga: Vilken senareläggning av bokföringen har bolaget valt: ingen (så snart det kan ske), efter månaden, efter kvartalet eller efter året?

### Normal nettoomsättning per år
Kod: normal_turnover
Typ: belopp (kr)
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-BFL-02, R-BFL-03, R-BFL-07
Fråga: Ungefär hur stor är nettoomsättningen ett normalt år?

## Skatter

### Arbetsgivare
Kod: is_employer
Typ: ja/nej
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-FRIST-07, R-FRIST-08
Fråga: Är bolaget registrerat som arbetsgivare hos Skatteverket?

### Preliminärskatt
Kod: has_preliminary_tax
Typ: ja/nej
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-FRIST-09
Fråga: Har Skatteverket beslutat om debiterad preliminärskatt (F-skatt eller särskild A-skatt) att betala varje månad?

### Handel inom EU
Kod: eu_trade
Typ: ja/nej
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-BFL-02, R-FRIST-04, R-FRIST-05, R-FRIST-06
Fråga: Köper eller säljer bolaget varor som skickas mellan EU-länder, eller tjänster från eller till företag i andra EU-länder, till exempel molntjänster från Irland?

### Momsunderlag över 40 mnkr
Kod: large_taxpayer
Typ: ja/nej
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-FRIST-01, R-FRIST-02, R-FRIST-03, R-FRIST-07, R-FRIST-08, R-FRIST-09
Fråga: Väntas momsunderlaget för beskattningsåret bli mer än 40 miljoner kronor, utan inköp från andra EU-länder och import?

## Sammanhang

### Bransch
Kod: industry
Typ: text
Gäller: AB, EF
Obligatoriskt: nej
Ändras över tiden: nej
Styr: Claudes förståelse av underlag
Fråga: Vad gör bolaget?

### Om bolaget
Kod: notes
Typ: text
Gäller: AB, EF
Obligatoriskt: nej
Ändras över tiden: nej
Styr: Claudes förståelse av bolaget
Fråga: Finns det något mer som Claude bör veta om bolaget?
