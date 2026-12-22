# language: sv
Egenskap: Kärnan fyller i INK2 ur bokföringen och visar hur

  Bakgrund:
    Givet ett arkiv med definitioner för de fält på INK2 som scenariot nämner

  # SKV 294, punkt 1.1 och 1.2
  Abstrakt Scenario: Resultatet förs till sidan 1
    Givet överskottet <4.15>, underskottet <4.16> och spärrat underskott <4.14c>
    När blanketten fylls i
    Så är "ink2 1.1" <1.1> och "ink2 1.2" <1.2>

    Exempel:
      | 4.15  | 4.16  | 4.14c  | 1.1   | 1.2    |
      | 50000 | 0     | 0      | 50000 | 0      |
      | 0     | 80000 | 0      | 0     | 80000  |
      | 0     | 80000 | 100000 | 0     | 180000 |
      | 50000 | 0     | 100000 | 50000 | 100000 |

  # Inkomstskattelagen 30 kap. 6 a §
  Abstrakt Scenario: Schablonintäkt på periodiseringsfonder
    Givet periodiseringsfonder på 100000 kr vid beskattningsårets ingång
    Och ett tolv månader långt beskattningsår som går ut "<slut>"
    När blanketten fylls i
    Så är "ink2 4.6a" <belopp>

    Exempel:
      | slut       | belopp |
      | 2025-12-31 | 1960   |
      | 2026-06-30 | 2550   |

  # SKV 294, punkt 4.6 d
  Scenario: Återföring av en periodiseringsfond från 2020 räknas upp
    Givet svaret att 100000 kr avsatt räkenskapsåret 2020 återförs räkenskapsåret 2026
    När blanketten fylls i
    Så är "ink2 4.6d" 4000

  # SKV 294, exemplet Restvärdesavskrivning
  Scenario: Restvärdesavskrivning fyller både plus och minus
    Givet bokförda avskrivningar på inventarier på 50000 kr
    Och skattemässig restvärdesavskrivning på 25000 kr
    När blanketten fylls i
    Så är "ink2 4.9" plus 50000 och minus 25000
    Och "ink2 4.19" är 50000

  Scenario: Kompetens som saknas i arkivet syns
    Givet att "ink2 4.8a" inte är definierat i arkivet
    När blanketten fylls i
    Så har "ink2 4.8a" statusen "NOT_DEFINED"

  Scenario: Fälten räknas i beroendeordning
    Givet att "ink2 1.1" hämtar "ink2 4.15", som står senare på blanketten och är ett överskott
    När "ink2 4.3c" ändras från 0 till 1200 kr och blanketten fylls i igen
    Så ökar både "ink2 4.15" och "ink2 1.1" med 1200 kr

  Scenario: Ett konto utan fält upptäcks
    Givet ett konto med saldo som inget fält tar med
    När blanketten fylls i
    Så rapporteras kontot med "UNMAPPED_ACCOUNT"

  Scenario: En bedömning som saknas syns och blir inte noll
    Givet att "ink2 4.3c" inte är besvarat
    När blanketten fylls i
    Så har "ink2 4.3c" statusen "NEEDS_ANSWER"
    Och "ink2 1.1" och "ink2 1.2" har statusen "NEEDS_ANSWER"

  Scenario: Ett belopp går att följa till bokföringen
    Givet saldot 250000 kr på konto 1930
    När blanketten fylls i
    Så visar spåret för "ink2 2.26" kontot 1930 med saldot 250000 kr
