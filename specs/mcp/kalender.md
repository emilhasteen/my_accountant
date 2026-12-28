---
id: mcp/kalender
titel: Visa, bocka av, ändra och lägga till i bolagets kalender via Claude
status: klar för bygg
beroenden: [mcp/lasverktyg, karna/kalender, minne/foretagsprofil, minne/arenden]
äger:
  - src/my_accountant/mcp/calendar_tools.py
  - migrations/versions/*_kalender.py
  - tests/mcp/test_calendar_tools.py
kontext: [docs/arkitektur.md, regelverk/README.md]
ensam: true
---

# Kalendern som MCP-verktyg

## Mål

Emil frågar Claude vad som är på gång för ett bolag och får aktiviteterna i
datumordning, med det som är försenat först. Varje bolag har sin egen kalender,
med lagstyrda aktiviteter och egna som Emil lägger till och ändrar när han vill.

## Checklista

- Vem: Emil via Claude.
- Startar: ett verktygsanrop.
- Bolagsformer: AB och enskild firma, enligt `karna/kalender`.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna; varje aktivitet pekar på sin regel i `regelverk/frister.md`.
- Oåterkalleligt: inget. Att bocka av en aktivitet lämnar ingen deklaration och
  bokför inget. En avbockning kan ångras.
- Test: scenarierna, plus att ett bolags avbockningar aldrig syns för ett annat, och att
  en kod alltid ger den aktivitet som visades på raden.

## Gränssnitt

- `visa_kalender(fran?, till?)`: aktivitet, period, sista dag, status och regel.
  Status är `kommande`, `försenad` eller `klar`. Utan datum visas 90 dagar framåt,
  allt försenat och det som klarmarkerats de senaste 30 dagarna. Varje rad har ett
  nummer från 1, som användaren ser, och en `kod`: sex tecken som räknas fram ur bolag,
  aktivitet och period. Koden är densamma även om kalendern ändras, och inget sparas när
  listan visas.
- `klarmarkera(rader, klar)`: en eller flera koder på en gång. Användaren skriver "1,2,3
  klar", och Claude skickar koderna från listan som visades senast. `klar = false` ångrar:
  "ångra 2". Sparar vem och när, även för det som ångras. Svaret räknar upp aktivitet
  och period för varje ändrad rad, och för sig de som redan hade den statusen. Är någon
  kod okänd ändras inget. "Ångra" utan nummer gäller raderna som ändrades senast.
- `lagg_till_aktivitet(namn, forsta_datum, intervall, sista_datum?)`: en egen
  återkommande aktivitet för bolaget. Intervallet är månad, kvartal eller år.
- `andra_aktivitet(aktivitet, fran, namn?, intervall?, nasta_datum?)`: ändrar en egen
  aktivitet från ett datum. Tidigare tillfällen och avbockningar ligger kvar.
- `satt_egen_dag(aktivitet, period, dag?, anledning)`: en egen dag för ett enda tillfälle,
  till exempel ett beviljat anstånd eller en tidigare intern dag. Lagens dag visas alltid
  bredvid, och status räknas mot den egna dagen. Utan `dag` tas den egna dagen bort.
- `koppla_arende(aktivitet, period, arende, ta_bort?)`: knyter ett ärende till ett tillfälle,
  med ärendets nummer (`minne/arenden`). Kalendern visar nummer, titel och status för de
  kopplade ärendena. Kopplingen ändrar inget i ärendet, och ett öppet ärende hindrar inte
  att aktiviteten bockas av, men svaret säger att det finns.
- `avsluta_aktivitet(aktivitet, fran)`: inga nya tillfällen från datumet; tidigare
  tillfällen och avbockningar finns kvar. En lagstyrd aktivitet kan inte
  avslutas eller ändras, bara få en egen dag. Den följer bolagets uppgifter: slutar bolaget
  vara arbetsgivare försvinner arbetsgivardeklarationen från det datumet.
- Saknas en uppgift om bolaget, till exempel momsperiod, säger svaret vilken och
  hänvisar till onboardingen (`mcp/onboarding`).
- Räkenskapsåren kommer ur kopian av Fortnox. Finns de inte där räknas de ur
  räkenskapsårets sista månad i företagsprofilen, och svaret säger det.
- Skrivande verktyg har `anrop_id`. Inget verktyg tar tenant-id; sessionen bestämmer bolaget.
- Datumen räknas fram vid varje anrop. Bara avbockningar, egna dagar, ärendekopplingar
  och egna aktiviteter lagras, med vem och när, bakom RLS. Tabellerna skapas med
  `tenant_table` ur `data/schema`.
- Andra delar av appen, som blanketter och bokslut, pekar på ett tillfälle med dess
  aktivitet och period (`kind` och `period` i `karna/kalender`). De ändras aldrig.

## Utanför

- Att lämna deklarationer eller betala.
- Att starta agentgrafer när en aktivitet närmar sig (`agenter/fler-grafer`).
- En samlad lista för alla bolag (`mcp/kalender-alla`).
- Prenumerationslänk till en vanlig kalender och påminnelser via e-post.
- Att samla in bolagets uppgifter (`mcp/onboarding`).
- Att fylla i deklarationen (`mcp/blanketter`) och att skapa eller ändra ärenden
  (`mcp/arenden`).
