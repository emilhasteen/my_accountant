# language: sv
Egenskap: Räkenskapsår delas i perioder, och låsta perioder ändras aldrig

  Scenario: Bokföring i en låst period underkänns
    Givet räkenskapsåret 2026 med januari till mars låsta
    När en verifikation med bokföringsdag "2026-03-14" kontrolleras
    Så underkänns den med felet "PERIOD_LOCKED"
    Och är närmaste öppna dag "2026-04-01"

  # BFL 5 kap. 5 §
  Scenario: Rättelse av en post i en låst period bokförs i öppen period
    Givet räkenskapsåret 2026 med januari till mars låsta och verifikationen "V1" i mars
    När "V1" rättas med bokföringsdag "2026-04-02"
    Så godkänns rättelsen i april och pekar på "V1"

  Scenario: Bokföring utanför räkenskapsåren underkänns
    Givet räkenskapsåret 2026 utan låsta perioder
    När en verifikation med bokföringsdag "2027-01-01" kontrolleras
    Så underkänns den med felet "OUTSIDE_FINANCIAL_YEAR"

  Scenario: En låst period kan inte låsas upp
    Givet räkenskapsåret 2026 med januari till mars låsta
    När någon försöker låsa upp mars
    Så finns det inget sätt att göra det

  Scenario: Perioder låses i ordning
    Givet räkenskapsåret 2026 utan låsta perioder
    När mars låses
    Så avvisas låsningen och alla perioder är öppna

  Scenario: Januari kan låsas medan förra årets bokslut är öppet
    Givet räkenskapsåren 2025 och 2026 utan låsta perioder
    När januari 2026 låses
    Så är januari 2026 låst och december 2025 öppen

  # BFL 3 kap. 1 och 3 §§
  Abstrakt Scenario: Räkenskapsårets längd följer lagen
    När ett räkenskapsår för "<bolagsform>" skapas från "<start>" till "<slut>" med avvikelsen "<avvikelse>"
    Så är resultatet "<resultat>"

    Exempel:
      | bolagsform | start      | slut       | avvikelse | resultat |
      | AB         | 2026-01-01 | 2026-12-31 | ingen     | giltigt  |
      | AB         | 2026-05-01 | 2027-04-30 | ingen     | giltigt  |
      | EF         | 2026-05-01 | 2027-04-30 | ingen     | ogiltigt |
      | EF         | 2026-03-17 | 2026-12-31 | STARTED   | giltigt  |
      | AB         | 2026-01-01 | 2026-06-30 | ingen     | ogiltigt |
      | AB         | 2026-07-01 | 2027-12-31 | STARTED   | giltigt  |
      | AB         | 2026-06-30 | 2027-12-31 | STARTED   | ogiltigt |
      | AB         | 2026-01-01 | 2026-08-15 | CEASED    | giltigt  |
      | AB         | 2026-01-01 | 2027-02-28 | CEASED    | ogiltigt |
