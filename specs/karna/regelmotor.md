---
id: karna/regelmotor
titel: Regelpaket med versionerade regelparametrar
status: klar för bygg
beroenden: [regelverk/bokforingslagen, regelverk/frister, karna/perioder, karna/pengar]
äger:
  - src/my_accountant/rules/**
  - tests/rules/**
kontext:
  - regelverk/bokforingslagen.md
  - regelverk/frister.md
  - docs/adr/0004-regelverk-som-versionerad-data.md
  - docs/ordlista.md
ensam: true
---

# Regelmotorn

## Mål

Regelparametrar (frister, senareläggning, kontantmetodens gräns) läses från ett
versionerat regelpaket, inte från konstanter i koden. Regelmotorn svarar också på när en
affärshändelse senast ska vara bokförd och vilken dag som är nästa vardag. Den är ren kod:
samma indata och regelpaket ger alltid samma svar. Ingen LLM räknar datum.

## Checklista

- Vem: `karna/kalender`, `karna/bokforingsmetod`, `karna/moms` och senare bevakningen av
  obokförda händelser.
- Startar: ett anrop. Regelpaketet läses in en gång när appen startar.
- Bolagsformer: AB och enskild firma, enligt raden `Gäller:` i varje regel.
- Bokföringsmetod: med kontantmetoden räknas fristen från betalningen (BFNAR 2013:2
  p. 3.15), med faktureringsmetoden från affärshändelsen.
- Lagregler: parametrarna i `regelverk/bokforingslagen.md` och `regelverk/frister.md`, och
  helgregeln i lagen (1930:173) 2 §. Helgdagarna står i lagen (1989:253).
- Oåterkalleligt: inget.
- Test: scenarierna plus invarianter: varje parameter i regelfilerna finns i det senaste
  regelpaketet med samma värde och enhet, och tvärtom; en framflyttad dag är alltid en
  vardag och aldrig tidigare än den ursprungliga; en frist blir aldrig tidigare av en
  längre senareläggning.

## Gränssnitt

- Ett regelpaket är en TOML-fil i `src/my_accountant/rules/packages/`, till exempel
  `2026.1.toml`, med version, första dag för de räkenskapsår det gäller och parametrar per
  regel-id. En fil som har använts ändras aldrig: en rättelse eller ny lag blir en ny fil.
- `package_for(financial_year) -> RulePackage`: det senaste paketet som gäller år som
  börjar den dagen. Finns inget blir det felet `NO_RULE_PACKAGE`, aldrig ett närliggande
  paket. `2026.1` gäller räkenskapsår som börjar 2026-01-01 eller senare.
- `RulePackage`: `version`, `rule(rule_id)` med `source`, `applies_to` och parametrar som
  `Money`, heltal, månad och dag. Okänd regel eller parameter ger ett fel.
- `is_holiday(day)`: allmän helgdag, söndag inräknad. `next_weekday(day)`: dagen själv
  eller nästa dag som inte är lördag, söndag, helgdag, midsommarafton, julafton eller
  nyårsafton.
- `latest_booking_day(event, terms, rules) -> BookingDeadline` med datum, regel-id och
  regelpaketets version:
  - `event`: `date`, `paid_on` (kan saknas) och `is_cash`. Kontant är sedlar, mynt och
    mottagna checkar. En banköverföring är inte kontant (BFNAR 2013:2 p. 1.9).
  - `terms`: bokföringsmetod, vald senareläggning, normal nettoomsättning och
    räkenskapsår, ur företagsprofilen.
  - En kontant händelse: nästa arbetsdag, som är en helgfri dag måndag till fredag. Är
    den mer än fyra dagar bort gäller dagen efter händelsen (p. 3.2).
  - Övriga: månads-, kvartals- eller årsfristen enligt vald senareläggning.
  - Med `NONE` finns ingen fast dag i lagen ("så snart det kan ske"). Då är svaret utan
    datum, och regeln anges ändå.
  - Med kontantmetoden har en obetald händelse sista dag först vid betalningen. Vid
    räkenskapsårets slut bokförs den ändå (`karna/bokforingsmetod`).
- Tillåter inte nettoomsättningen den valda senareläggningen blir det felet
  `DEFERRAL_NOT_ALLOWED`. Årsfristen kräver också högst 50 verifikationer och 250
  affärshändelser, som anroparen skickar med. Saknas de blir det samma fel.
- Fristerna på 50 och 60 dagar flyttas inte vid helg. Det är den försiktiga tolkningen.

Att verifiera: BFNAR 2013:2 p. 3.2 säger bara "några dagar". Fyra dagar är vår tolkning, så
att en vanlig helg ryms men inte hela påsken. Stäm av med revisor.

## Utanför

- Deklarationsfrister per bolag (`karna/kalender`).
- Årsfristen för enskild firma fram till inkomstdeklarationen (p. 3.9).
- Momssatser. De kommer i ett nytt regelpaket med `regelverk/moms`.
