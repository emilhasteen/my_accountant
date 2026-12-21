# language: sv
# Utkast.
Egenskap: Låsta perioder ändras aldrig

  Scenario: Bokföring i en låst period underkänns
    Givet räkenskapsåret 2026 med mars låst
    När en verifikation daterad "2026-03-14" valideras
    Så underkänns den med felet "PERIOD_LOCKED"

  Scenario: Rättelse av en post i en låst period bokförs i öppen period
    Givet räkenskapsåret 2026 med mars låst och verifikationen "V1" i mars
    När "V1" rättas den "2026-04-02"
    Så bokförs rättelsen i april och pekar på "V1"
