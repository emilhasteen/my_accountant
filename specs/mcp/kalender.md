---
id: mcp/kalender
titel: Visa och bocka av bolagets kalender via Claude
status: utkast
beroenden: [mcp/lasverktyg, karna/kalender, minne/foretagsprofil]
äger:
  - src/my_accountant/mcp/calendar_tools.py
  - tests/mcp/test_calendar_tools.py
kontext: [docs/arkitektur.md, regelverk/README.md]
ensam: false
---

# Kalendern som MCP-verktyg

## Mål

Emil frågar Claude vad som är på gång för ett bolag och får aktiviteterna i
datumordning, med det som är försenat först. Varje bolag har sin egen kalender.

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
- Inget verktyg tar tenant-id; sessionen bestämmer bolaget.
- Datumen räknas fram vid varje anrop. Bara avbockningar lagras, bakom RLS.
  Tabellen för dem ägs av `data/schema`.

## Utanför

- Att lämna deklarationer eller betala.
- Att starta agentgrafer när en aktivitet närmar sig (`agenter/fler-grafer`).
- En samlad vy över flera bolag.

## Öppna frågor

1. Var ska du se kalendern? A) bara genom att fråga Claude (rekommenderas, minst att
   bygga), B) A plus en prenumerationslänk till din vanliga kalender, C) A plus
   påminnelser via e-post.
2. Hur blir en aktivitet klar? A) du säger till Claude att den är klar
   (rekommenderas), B) appen föreslår klar när den ser det i bokföringen och du
   bekräftar, C) ingen status, bara datum.
