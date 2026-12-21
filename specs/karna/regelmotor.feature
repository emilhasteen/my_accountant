# language: sv
# Utkast.
Egenskap: Regelparametrar kommer från ett versionerat regelpaket

  # BFL 5 kap. 2 §
  Scenario: Kontant betalning en fredag ska bokföras senast måndag
    Givet en kontant betalning fredagen "2026-03-13"
    När senaste bokföringsdag beräknas
    Så är den "2026-03-16"

  Scenario: Varje räkenskapsår pekar på en regelpaketsversion
    Givet räkenskapsåret 2026 med regelpaketet "2026.1"
    När regeln för senareläggning slås upp
    Så kommer värdet från "2026.1"
