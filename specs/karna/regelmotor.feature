# language: sv
Egenskap: Regelparametrar kommer från ett versionerat regelpaket

  # BFL 5 kap. 2 §
  Abstrakt Scenario: En kontant betalning ska bokföras senast nästa arbetsdag
    Givet en kontant betalning "<betald>"
    När senaste bokföringsdag beräknas
    Så är den "<senast>"

    Exempel:
      | betald     | senast     |
      | 2026-03-11 | 2026-03-12 |
      | 2026-03-13 | 2026-03-16 |

  # BFNAR 2013:2 p. 3.2
  Scenario: En lång helg skjuter inte upp en kontant betalning
    Givet en kontant betalning "2026-04-02", dagen före långfredagen
    När senaste bokföringsdag beräknas
    Så är den "2026-04-03"

  # BFNAR 2013:2 p. 3.6–3.8
  Abstrakt Scenario: Vald senareläggning styr sista dagen
    Givet ett bolag med faktureringsmetoden, senareläggning "<val>", låg nettoomsättning och få verifikationer
    Och en leverantörsfaktura daterad "2026-02-10"
    När senaste bokföringsdag beräknas
    Så är den "<senast>"

    Exempel:
      | val     | senast     |
      | MONTH   | 2026-04-19 |
      | QUARTER | 2026-05-20 |
      | YEAR    | 2027-03-01 |

  # BFNAR 2013:2 p. 3.7
  Scenario: Ett för stort bolag får inte vänta till efter kvartalet
    Givet ett bolag med nettoomsättning 3 000 001 kr och senareläggning "QUARTER"
    När senaste bokföringsdag beräknas
    Så underkänns den med felet "DEFERRAL_NOT_ALLOWED"

  # BFNAR 2013:2 p. 3.15
  Scenario: Med kontantmetoden räknas fristen från betalningen
    Givet ett bolag med kontantmetoden och senareläggning "MONTH"
    Och en leverantörsfaktura daterad "2026-02-10" som betalas "2026-03-05"
    När senaste bokföringsdag beräknas
    Så är den "2026-05-20"

  # Lagen (1930:173) 2 §
  Abstrakt Scenario: En frist på en helgdag flyttas till nästa vardag
    Givet en frist som infaller "<dag>"
    När nästa vardag beräknas
    Så är den "<vardag>"

    Exempel:
      | dag        | vardag     |
      | 2026-06-12 | 2026-06-12 |
      | 2026-06-19 | 2026-06-22 |
      | 2027-03-26 | 2027-03-30 |

  Scenario: Varje räkenskapsår pekar på en regelpaketsversion
    Givet räkenskapsåret 2026
    När regeln för senareläggning slås upp
    Så kommer värdet från regelpaketet "2026.1"

  Scenario: Ett år utan regelpaket gissas aldrig
    Givet räkenskapsåret 2019
    När regeln för senareläggning slås upp
    Så underkänns det med felet "NO_RULE_PACKAGE"

  Scenario: Regelpaketet och regelfilerna säger samma sak
    Givet regelfilerna "regelverk/bokforingslagen.md" och "regelverk/frister.md"
    När de jämförs med det senaste regelpaketet
    Så har varje parameter samma värde och enhet i båda
