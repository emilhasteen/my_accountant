---
id: karna/preliminar-inkomstdeklaration
titel: Preliminär inkomstdeklaration två gånger per år i stället för preliminärskatt varje månad
status: klar för bygg
beroenden: [karna/kalender, mcp/kalender, mcp/avstamning-i-kalendern]
äger:
  - src/my_accountant/ledger/calendar.py
  - src/my_accountant/mcp/calendar_tools.py
  - tests/ledger/test_calendar.py
  - tests/mcp/test_calendar_tools.py
  - tests/mcp/test_all_companies.py
kontext:
  - specs/karna/kalender.md
  - specs/mcp/kalender.md
  - regelverk/frister.md
  - docs/ordlista.md
ensam: true
---

# Preliminär inkomstdeklaration i kalendern

## Mål

Kalendern påminner om att lämna in en preliminär inkomstdeklaration när räkenskapsåret
börjar och sex månader senare. Aktiviteten ersätter "preliminärskatt", den månatliga
betalningen, som inte längre finns i kalendern för något bolag.

## Checklista

- Vem: Emil via Claude, i bolagets kalender och i listan för alla bolag.
- Startar: kalendern visas.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: påverkar inte.
- Lagregler: datumen är Emils rutin, inte en lagfrist, så `rule_id` är tomt. En preliminär
  inkomstdeklaration får lämnas när som helst (SFL 28 kap. 5 §). Den måste lämnas när skatten
  väntas bli betydligt högre: senast en månad före beskattningsåret (3 §), eller inom 14 dagar
  när det visar sig under året (4 §). Kalendern bevakar inte de fallen.
- Oåterkalleligt: inget. Appen lämnar aldrig in deklarationen.
- Test: scenarierna. Invarianter: varje räkenskapsår ger högst två aktiviteter, ingen
  aktivitet har slaget `PRELIMINARY_TAX`, och övriga aktiviteter är oförändrade.

## Gränssnitt

- `ActivityKind.PRELIMINARY_TAX_RETURN`, "lämna in preliminär inkomstdeklaration", ersätter
  `ActivityKind.PRELIMINARY_TAX`. Slaget är nytt, så att en avbockad betalning aldrig räknas
  som en inlämnad deklaration. Avbockningar av betalningar ligger kvar i databasen men visas
  inte, och de stoppar aldrig kalendern.
- Första sista dagen är räkenskapsårets första dag. Den andra är samma dag sex månader
  senare, eller månadens sista dag om dagen inte finns. Ingen av dem flyttas vid helg.
- Slutar räkenskapsåret före den andra dagen finns bara den första. Ett förlängt år har
  också högst två.
- `period` är månaden som sista dagen infaller i, som `2027-01`.
- Aktiviteten finns bara om `has_preliminary_tax` är sant på sista dagen. Saknas uppgiften
  blir felet `INCOMPLETE_PROFILE`, som för övriga aktiviteter.
- Den kan få en egen dag, ärenden och klarmarkeras som andra aktiviteter, men inte avslutas.
- `R-FRIST-09` finns kvar i regelverket och regelpaketet, eftersom betalningen är ett lagkrav,
  men kalendern använder den inte.

## Utanför

- Påminnelse om att betala den debiterade preliminärskatten (SFL 62 kap. 4 §).
- Att räkna fram det förväntade resultatet eller fylla i deklarationen.
