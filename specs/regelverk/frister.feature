# language: sv
Egenskap: Frister finns som parametrar med källa

  Bakgrund:
    Givet regelfilen "regelverk/frister.md"

  Scenario: Varje frist har källa och villkor
    När fristerna läses
    Så har varje frist en källa, ett villkor för när den gäller och minst en parameter

  Abstrakt Scenario: Fristen citerar rätt lagrum
    När fristen för "<aktivitet>" med villkoret "<gäller>" läses
    Så är källan "<källa>"

    Exempel:
      | aktivitet                 | gäller                         | källa                         |
      | moms, månad               | ej större                      | SFL 26 kap. 26 och 27 §§      |
      | moms, månad               | större                         | SFL 26 kap. 30 §              |
      | moms, kvartal             | ej större                      | SFL 26 kap. 26 §              |
      | moms, helår               | EF utan EU-handel              | SFL 26 kap. 33 a §            |
      | moms, helår               | AB utan EU-handel              | SFL 26 kap. 33 b §            |
      | moms, helår               | med EU-handel                  | SFL 26 kap. 33 §              |
      | arbetsgivardeklaration    | ej större                      | SFL 26 kap. 26 och 32 §§      |
      | arbetsgivardeklaration    | större                         | SFL 26 kap. 30 §, 62 kap. 3 § |
      | debiterad preliminärskatt | F-skatt eller särskild A-skatt | SFL 62 kap. 4 §               |
      | inkomstdeklaration 2      | AB                             | SFL 32 kap. 2 §               |
      | inkomstdeklaration 1      | EF                             | SFL 32 kap. 1 §               |
      | årsstämma                 | AB                             | ABL 7 kap. 10 §               |
      | årsredovisning            | AB                             | ÅRL 8 kap. 3 och 6 §§         |
      | årsbokslut                | EF                             | BFL 6 kap. 7 §                |

  # SFL 26 kap. 33 b §, 32 kap. 2 §
  Abstrakt Scenario: Ett aktiebolags årsfrister beror på när beskattningsåret går ut
    När fristerna för ett beskattningsår som går ut "<slut>" läses
    Så är sista dagen för helårsmoms "<moms>" och för inkomstdeklaration "<inkomst>"

    Exempel:
      | slut        | moms        | inkomst    |
      | 31 december | 17 augusti  | 1 augusti  |
      | 30 april    | 12 december | 1 december |
      | 30 juni     | 17 januari  | 15 januari |
      | 31 augusti  | 12 april    | 1 april    |

  # Lagen (1930:173) 2 §
  Scenario: Helgregeln finns som regel
    När helgregeln läses
    Så omfattar den lördag, söndag, allmän helgdag, midsommarafton, julafton och nyårsafton
