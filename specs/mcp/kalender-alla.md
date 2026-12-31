---
id: mcp/kalender-alla
titel: Lista och klarmarkera alla bolags aktiviteter på en gång via Claude
status: byggd
beroenden: [mcp/kalender, mcp/server, api/grund]
äger:
  - src/my_accountant/mcp/all_companies.py
  - src/my_accountant/mcp/server.py
  - src/my_accountant/api/tokens.py
  - migrations/versions/*_alla_bolag.py
  - tests/mcp/test_all_companies.py
  - tests/mcp/test_server.py
kontext:
  - docs/adr/0003-postgres-rls-per-tenant.md
  - docs/adr/0012-extern-inloggning.md
  - docs/adr/0016-anslutning-for-alla-bolags-kalendrar.md
  - specs/mcp/server.md
  - specs/mcp/kalender.md
ensam: true
---

# Kalendern för alla bolag

## Mål

Emil frågar Claude vilka frister som är på gång och får en lista över alla bolag där han
har en roll, i datumordning och med det försenade först. Han kan klarmarkera
rader och ångra direkt i listan, även medan han arbetar med ett bolags bokföring i samma
chatt. Listan visar bara kalendern. Bokföring, ärenden och företagsprofiler går inte att nå härifrån.

## Checklista

- Vem: Emil, eller en läsare med roll i flera bolag, via Claude.
- Startar: ett verktygsanrop.
- Bolagsformer: AB och enskild firma, blandat i samma lista.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna. Datumen kommer från `karna/kalender`.
- Oåterkalleligt: inget. En klarmarkering lämnar och bokför inget och kan ångras.
- Test: scenarierna via MCP-klienten mot riktig Postgres. Invarianter: listan är exakt
  summan av `visa_kalender` för varje bolag där användaren har en roll, en klarmarkering
  ändrar bara raderna som angavs, och ett bolag
  utan roll syns aldrig, inte ens med namn.

## Gränssnitt

- En egen anslutning på `/alla-bolag/mcp`, med en egen mottagare (`aud`) i token. En token
  härifrån ger 401 på ett bolags adress, och tvärtom.
- `visa_alla_kalendrar(fran?, till?)`: bolag, aktivitet, period, sista dag och status, som i
  `visa_kalender`, med samma urval utan datum. Raderna numreras genom hela listan.
- `utan_kalender`: bolag som saknar uppgifter, med vilken uppgift som saknas. Ett bolag
  utelämnas aldrig tyst, och de andra bolagen visas ändå.
- Bolagen är de där användaren har en roll just då. De slås upp med en egen policy på
  `members` som bara visar användarens egna rader.
- Varje bolag läses i en egen `tenant_session`, som inte kan skriva när listan visas. Ingen fråga i
  databasen gäller flera bolag samtidigt, och RLS är oförändrad på övriga tabeller.
- `klarmarkera(rader, klar)`: som i `mcp/kalender`, med rader från flera bolag i samma
  anrop. Koden räknas fram ur bolaget också, så raden avgör vilket bolag som gäller. Den
  söks bara bland bolag där användaren har en roll. Alla rader prövas innan något ändras:
  är en kod okänd, är användaren bara läsare i något av bolagen, eller ångras en avstämning
  som är godkänd (`RECONCILED` i `mcp/avstamning-i-kalendern`), ändras inget och svaret säger
  varför. Varje bolag skrivs i sin egen `tenant_session`, svaret anger bolag
  för varje ändrad rad, och samma `anrop_id` kan skickas igen om något avbröts.
- Inget verktyg tar tenant-id.
- `mcp/bolagskod` lägger till bolagens egna verktyg på samma adress, bakom en bolagskod
  (ADR 0021).

### Tillsammans med ett bolags anslutning

- "Alla bolag" kan vara på i samma chatt som ett bolags anslutning. Instruktionerna i
  `mcp/server.py` ändras: Claude frågar bara vilket bolag som gäller när flera bolags egna
  anslutningar är på, och "Alla bolag" räknas inte dit.
- Bokföring och ärenden gäller alltid bolaget vars egen anslutning är på, även när rader för
  andra bolag nyss har visats. Handlar frågan om ett annat bolags bokföring säger
  Claude att det bolagets anslutning behövs.
- "1,2,3 klar" gäller listan som visades senast, och skickas till anslutningen som visade den.

## Utanför

- Att ändra eller lägga till aktiviteter, egna dagar och ärenden. Det görs i bolagets egen chatt (`mcp/kalender`).
- Andra uppgifter över flera bolag, som saldon och ärenden.
- Påminnelser och prenumerationslänk till en vanlig kalender.
