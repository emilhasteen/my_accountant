---
id: mcp/kalender
titel: Visa, bocka av och lägga till i bolagets kalender via Claude
status: klar för bygg
beroenden: [mcp/lasverktyg, karna/kalender, minne/foretagsprofil]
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
med lagstyrda aktiviteter och egna som Emil lägger till.

## Checklista

- Vem: Emil via Claude.
- Startar: ett verktygsanrop.
- Bolagsformer: AB och enskild firma, enligt `karna/kalender`.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna; varje aktivitet pekar på sin regel i `regelverk/frister.md`.
- Oåterkalleligt: inget. Att bocka av en aktivitet lämnar ingen deklaration och
  bokför inget. En avbockning kan ångras.
- Test: scenarierna, plus att ett bolags avbockningar aldrig syns för ett annat.

## Gränssnitt

- `visa_kalender(från, till)`: aktivitet, period, sista dag, status och regel.
  Status är `kommande`, `försenad` eller `klar`. Utan datum visas 90 dagar framåt
  och allt försenat.
- `markera_aktivitet(aktivitet, period, klar)`: sparar vem och när.
- `lägg_till_aktivitet(namn, första_datum, intervall, sista_datum)`: en egen
  återkommande aktivitet för bolaget. Intervallet är månad, kvartal eller år.
- `avsluta_aktivitet(aktivitet, från)`: inga nya tillfällen från datumet; tidigare
  tillfällen och avbockningar finns kvar. Lagstyrda aktiviteter kan inte avslutas.
- Saknas en uppgift om bolaget, till exempel momsperiod, säger svaret vilken och
  hänvisar till onboardingen (`mcp/onboarding`).
- Inget verktyg tar tenant-id; sessionen bestämmer bolaget.
- Datumen räknas fram vid varje anrop. Bara avbockningar och egna
  aktiviteter lagras, bakom RLS. Tabellerna skapas med `tenant_table` ur `data/schema`.

## Utanför

- Att lämna deklarationer eller betala.
- Att starta agentgrafer när en aktivitet närmar sig (`agenter/fler-grafer`).
- En samlad lista för alla bolag (`mcp/kalender-alla`).
- Prenumerationslänk till en vanlig kalender och påminnelser via e-post.
- Att samla in bolagets uppgifter (`mcp/onboarding`).
