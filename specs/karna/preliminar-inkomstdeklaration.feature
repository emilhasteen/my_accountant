# language: sv
Egenskap: Kalendern påminner om preliminär inkomstdeklaration två gånger per år

  Abstrakt Scenario: Inlämning när räkenskapsåret börjar och sex månader senare
    Givet ett bolag med preliminärskatt och ett räkenskapsår från "<start>" till "<slut>"
    När aktiviteterna "lämna in preliminär inkomstdeklaration" för räkenskapsåret beräknas
    Så är sista dagarna "<första>" och "<andra>"

    Exempel:
      | start      | slut       | första     | andra      |
      | 2027-01-01 | 2027-12-31 | 2027-01-01 | 2027-07-01 |
      | 2026-05-01 | 2027-04-30 | 2026-05-01 | 2026-11-01 |
      | 2026-07-01 | 2027-06-30 | 2026-07-01 | 2027-01-01 |

  Scenario: Ett kort räkenskapsår har bara den första inlämningen
    Givet ett bolag med preliminärskatt och ett räkenskapsår från "2027-01-01" till "2027-04-30"
    När aktiviteterna "lämna in preliminär inkomstdeklaration" för räkenskapsåret beräknas
    Så är den enda sista dagen "2027-01-01"

  Scenario: Den månatliga betalningen finns inte i kalendern
    Givet ett bolag med preliminärskatt och ett räkenskapsår från "2027-01-01" till "2027-12-31"
    När kalendern för 2027 beräknas
    Så saknas aktiviteten "preliminärskatt"

  Scenario: Ett bolag utan preliminärskatt har ingen inlämning
    Givet ett bolag utan preliminärskatt
    När kalendern för 2027 beräknas
    Så saknas aktiviteten "lämna in preliminär inkomstdeklaration"

  Scenario: En avbockad betalning gör inte inlämningen klar
    Givet att betalningen av preliminärskatt för "2027-01" är avbockad sedan tidigare
    När kalendern för januari 2027 visas
    Så är "lämna in preliminär inkomstdeklaration" för "2027-01" inte klar
