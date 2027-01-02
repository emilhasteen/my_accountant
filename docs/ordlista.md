# Ordlista: svenska termer och namn i koden

Kontexten är på svenska och koden på engelska. Den här tabellen är den enda
översättningen. Saknas en term: lägg till den här i samma PR som koden.

| Svenska | I koden | Anmärkning |
|---|---|---|
| verifikation | `Voucher` | Fortnox API kallar dem vouchers |
| verifikationsrad, kontering | `VoucherRow`, `posting` | en rad med konto, debet eller kredit |
| verifikationsserie | `series` | sätts av Fortnox, t.ex. A, L eller D |
| verifikationsnummer | `VoucherNumber` | serie och nummer från Fortnox, t.ex. A12 |
| huvudbok | `ledger` | modulen `my_accountant.ledger` |
| journal | `journal` | kärnans modell i minnet, append-only |
| kopian (av Fortnox) | `LedgerCopy` | bara hämtningen skriver; Fortnox är master |
| kön (för SIE-export) | `Outbox` | godkända verifikationer som inte är bokförda än; inget skickas till Fortnox |
| konteringen i chatten | `PostingTable` | tabell per verifikation med konto, namn, debet, kredit och summa (ADR 0020) |
| SIE-export | `SieExport` | en SIE-fil av typ 4 som Emil läser in i Fortnox |
| konto, kontoplan | `Account`, `ChartOfAccounts` | BAS |
| debet, kredit | `debit`, `credit` | |
| belopp | `Money` | heltal i öre |
| öre | `ore` | `Money.ore: int` |
| räkenskapsår | `FinancialYear` | |
| period | `Period` | en kalendermånad; kvartal är en summering |
| avvikande räkenskapsår | `YearDeviation` | `STARTED`, `CHANGED`, `CEASED` (BFL 3 kap. 3 §) |
| låst period | `locked` | |
| rättelse, rättelseverifikation | `correction`, `CorrectionVoucher` | pekar på originalet |
| underlag | `SourceDocument` | faktura, kvitto, bankrad |
| tolkat underlag | `ExtractedSource` | uppgifterna ur ett underlag, samma typ för all kontering |
| affärshändelse | `BusinessEvent` | |
| motpart | `counterparty` | den som affärshändelsen gäller, t.ex. leverantör eller kund |
| bokföringsdag | `booking_date` | |
| transaktionsdag | `event_date` | dagen då affärshändelsen inträffade |
| bokföringsmetod | `AccountingMethod` | `CASH` (kontant), `ACCRUAL` (fakturering) |
| kontantmetoden | `AccountingMethod.CASH` | |
| faktureringsmetoden | `AccountingMethod.ACCRUAL` | |
| moms | `vat` | |
| momsperiod | `VatPeriod` | |
| momskod | `VatCode` | |
| omvänd skattskyldighet | `reverse_charge` | |
| bolagsform | `CompanyForm` | `AB`, `EF` (enskild firma) |
| aktiebolag | `CompanyForm.AB` | |
| enskild firma | `CompanyForm.EF` | |
| årsredovisning | `annual_report` | AB, K2 eller K3 |
| årsbokslut, förenklat årsbokslut | `year_end_closing`, `simplified_year_end_closing` | EF |
| bokslut | `closing` | |
| uppbokning | `accrual_entry` | vid kontantmetodens årsslut |
| aktivitet (i kalendern) | `CalendarActivity` | en återkommande skyldighet med sista dag |
| egen aktivitet | `CustomActivity` | läggs till per bolag, styrs inte av lag |
| arbetsgivardeklaration | `employer_return` | lämnas per månad |
| preliminärskatt, debiterad | `preliminary_tax` | F-skatt eller SA-skatt |
| preliminär inkomstdeklaration | `preliminary_tax_return` | lämnas in, till skillnad från preliminärskatten som betalas |
| företagsprofil | `CompanyProfile` | per tenant, i databasen |
| regelpaket | `RulePackage` | versionerad regeldata |
| regelparameter | `rule_parameter` | t.ex. antal dagar för senareläggning |
| förslag | `Proposal` | allt en agent vill göra är ett förslag |
| godkännande | `approval` | |
| blankett | `Form` | t.ex. INK2; delarna INK2R och INK2S hör till samma |
| fält (på en blankett), punkt | `FormField` | |
| fältnyckel | `FieldKey` | blankett och fält, t.ex. `ink2 1.1` |
| fältdefinition | `FieldDefinition` | regel, källa och giltighet för ett fält |
| blankettarkiv, kompetensarkiv | `FormArchive` | gemensamt för alla bolag, i databasen |
| skatteparameter | `TaxParameter` | t.ex. statslåneräntan, sparas i arkivet |
| ifylld blankett | `FilledForm` | |
| beskattningsperiod | `TaxPeriod` | t.ex. `2025P4`, efter när beskattningsåret går ut |
| bokföringsmall, mall | `PostingTemplate` | hur ett visst slags underlag konteras hos en tenant |
| instruktion (på ett underlag) | `PostingInstruction` | Emils text, sparas ordagrant |
| andel | `Share` | hundradels procent som heltal |
| eget uttag | `owner_withdrawal` | privat del i enskild firma |
| motkonto | `contra_account` | t.ex. leverantörsskuld eller bank |
| ärende | `Case` | något utestående att reda ut, i ärendebanken |
| inklistrad text (till ärendebanken) | `CaseIntake` | sparas ordagrant |
| avstämning | `reconciliation` | |
| bankavstämning | `bank_reconciliation` | |
| avstämningskonto | `ReconciliationAccount` | ett bankkonto eller en reskontra som bolaget stämmer av |
| kontoutdrag | `Statement` | bankens utdrag, eller kontot i huvudboken |
| reskontra | `Subledger` | kundreskontra `RECEIVABLES`, leverantörsreskontra `PAYABLES` |
| avvikelse (i en avstämning) | `difference` | extern källa minus bokföring |
| organisationsnummer | `org_number` | valideras med python-stdnum |
| personnummer | `personal_number` | |
| tenant | `tenant` | ett bokföringsskyldigt subjekt |
| bolagskod | `CompanyKey` | pekar ut bolaget som en chatt har valt, ger ingen behörighet |
| medlem | `Member` | en användare med en roll hos en tenant |
| ansvarig, läsare | `Role.MANAGER`, `Role.READER` | får skriva och godkänna, respektive bara läsa |
