---
id: mcp/avstamning-i-kalendern
titel: Månadens avstämning som aktivitet i kalendern
status: byggd
beroenden: [mcp/avstamning, mcp/kalender, mcp/kalender-alla]
äger:
  - src/my_accountant/ledger/calendar.py
  - src/my_accountant/mcp/calendar_tools.py
  - src/my_accountant/mcp/reconciliation_tools.py
  - src/my_accountant/memory/reconciliations.py
  - tests/ledger/test_calendar.py
  - tests/mcp/test_calendar_tools.py
  - tests/mcp/test_all_companies.py
  - tests/mcp/test_reconciliation_tools.py
  - tests/memory/test_reconciliations.py
kontext:
  - specs/karna/kalender.md
  - specs/mcp/kalender.md
  - specs/mcp/kalender-alla.md
  - specs/mcp/avstamning.md
  - specs/minne/avstamningar.md
ensam: true
---

# Avstämningen i kalendern

## Mål

Varje bolag som har något att stämma av får aktiviteten "avstämning" en gång i månaden i
samma kalender som moms och skatter. Den visar vad som återstår och blir klar när Emil har
godkänt månadens avstämningar.

## Checklista

- Vem: Emil via Claude, i bolagets kalender och i listan för alla bolag.
- Startar: kalendern visas, eller en avstämning godkänns.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: påverkar bara vad som ingår i månaden (`karna/avstamning`).
- Lagregler: inga. Datumet är Emils val och flyttas inte vid helg. `rule_id` är tomt.
- Oåterkalleligt: inget.
- Test: scenarierna. Invarianter: varje månad med något att stämma av har exakt en
  aktivitet, en månad utan har ingen, och övriga aktiviteter är oförändrade.

## Gränssnitt

- `ActivityKind.RECONCILIATION`, "avstämning". `period` är månaden som stäms av, som `2027-01`.
- Sista dagen är den sista dagen i månaden efter. Det är före momsen för bolag under
  40 mnkr, som förfaller tidigast den 12:e i andra månaden efter (SFL 26 kap. 26 §). Ett
  bolag som behöver bli klart tidigare sätter en egen dag per tillfälle.
- Aktiviteten finns från den första månaden som bolagets avstämningskonton gäller. Ett bolag
  utan avstämningskonton har den inte, och ingen annan kalender ändras.
- En aktivitet per månad, inte en per konto. Sparkonton som stäms av varje kvartal eller år
  ingår i rätt månad.
- `visa_kalender` visar hur många avstämningar som är godkända, till exempel "2 av 3 klara",
  och vad som saknas. Listan för alla bolag visar bara antalet, inga saldon eller konton.
- När det sista kontot för månaden godkänns blir aktiviteten klar, med den som godkände. Tas
  ett godkännande tillbaka, eller ändras ett underlag, blir den öppen igen. Det räknas fram
  ur avstämningarna vid varje anrop och sparas inte i kalendern.
- Emil kan klarmarkera den ändå. Svaret säger då vad som inte är avstämt. Den
  klarmarkeringen gäller tills Emil ångrar den, även om ett underlag ändras.
- En reskontra som börjar innan bokföringsmetoden är känd nekas när den läggs in
  (`INCOMPLETE_PROFILE`), så att en saknad uppgift aldrig stoppar resten av kalendern. Inget
  konto kan börja före bolagets första uppgift (`INVALID_DATE`).
- En aktivitet som är klar för att allt är godkänt kan inte ångras i kalendern. Felet
  `RECONCILED` hänvisar till `godkann_avstamning`, så att kalendern och avstämningen aldrig
  säger olika saker.
- Den kan få en egen dag och ärenden som andra aktiviteter. Den avslutas genom att
  avstämningskontona avslutas, inte med `avsluta_aktivitet`.
- Momsaktiviteten visar vilka avslutade månader i momsperioden som inte är godkända, även
  när Emil har klarmarkerat dem ändå. Det hindrar inget.
- Lagret läser ett bolags underlag en gång per anrop, så att kalendern inte blir långsammare
  för varje månad som går. `add_account` får en sista dag (`minne/avstamningar`).

## Utanför

- Påminnelser utanför kalendern.
- Att starta avstämningen automatiskt.
