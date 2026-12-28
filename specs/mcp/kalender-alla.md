---
id: mcp/kalender-alla
titel: Lista frister för alla bolag på en gång via Claude
status: utkast
beroenden: [mcp/kalender, mcp/server, api/grund]
äger:
  - src/my_accountant/mcp/all_companies.py
  - src/my_accountant/mcp/server.py
  - src/my_accountant/api/tokens.py
  - migrations/versions/*_alla_bolag.py
  - tests/mcp/test_all_companies.py
kontext:
  - docs/adr/0003-postgres-rls-per-tenant.md
  - docs/adr/0012-extern-inloggning.md
  - docs/adr/0016-lasande-anslutning-for-alla-bolag.md
  - specs/mcp/server.md
  - specs/mcp/kalender.md
ensam: true
---

# Kalendern för alla bolag

## Mål

Emil frågar Claude vilka frister som är på gång och får en lista över alla bolag där han
har en roll, i datumordning och med det försenade först. Listan visar bara kalendern.
Bokföring, ärenden och företagsprofiler går inte att nå härifrån.

## Checklista

- Vem: Emil, eller en läsare med roll i flera bolag, via Claude.
- Startar: ett verktygsanrop.
- Bolagsformer: AB och enskild firma, blandat i samma lista.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna. Datumen kommer från `karna/kalender`.
- Oåterkalleligt: inget. Anslutningen kan bara läsa.
- Test: scenarierna via MCP-klienten mot riktig Postgres. Invarianter: listan är exakt
  summan av `visa_kalender` för varje bolag där användaren har en roll, och ett bolag
  utan roll syns aldrig, inte ens med namn.

## Gränssnitt

- En egen anslutning på `/alla-bolag/mcp`, med en egen mottagare (`aud`) i token. En token
  härifrån ger 401 på ett bolags adress, och tvärtom.
- `visa_alla_kalendrar(från, till)`: bolag, aktivitet, period, sista dag och status, som i
  `visa_kalender`. Utan datum visas 90 dagar framåt och allt försenat.
- `utan_kalender`: bolag som saknar uppgifter, med vilken uppgift som saknas. Ett bolag
  utelämnas aldrig tyst, och de andra bolagen visas ändå.
- Bolagen är de där användaren har en roll just då. De slås upp med en egen policy på
  `members` som bara visar användarens egna rader.
- Varje bolag läses i en egen `tenant_session`, som inte kan skriva. Ingen fråga i
  databasen gäller flera bolag samtidigt, och RLS är oförändrad på övriga tabeller.
- Verktyget tar inget tenant-id.

## Utanför

- Att bocka av eller lägga till. Det görs i bolagets egen chatt (`mcp/kalender`).
- Andra uppgifter över flera bolag, som saldon och ärenden.
- Påminnelser och prenumerationslänk till en vanlig kalender.

## Öppna frågor

1. Hur ska listan nås? A) en egen anslutning, "Alla bolag", som bara kan läsa kalendern
   (rekommenderas), B) Claude frågar varje bolags anslutning i samma chatt. Inget nytt
   byggs, men alla bolags verktyg är då på samtidigt, C) listan finns i varje bolags
   anslutning. Då syns andra bolag i en chatt som gäller ett.
2. Hur får bolagen sina uppgifter till kalendern? A) Claude frågar efter dem först, och
   Fortnox fyller i dem när kopplingen finns (rekommenderas), B) vänta på Fortnox, som
   `mcp/onboarding` kräver i dag.
