# language: sv
# Utkast. Scenarierna kompletteras när de öppna frågorna är besvarade.
Egenskap: Momsregler finns som parametrar med giltighetstid

  Scenario: En momssats har källa och giltighetsdatum
    Givet regelfilen "regelverk/moms.md"
    När momssatserna läses
    Så har varje sats en källa, ett från-datum och vid behov ett till-datum

  Scenario: Satsen väljs efter affärshändelsens datum
    Givet en momssats som ändras ett visst datum
    När en affärshändelse dagen före och en dagen efter slås upp
    Så får de var sin sats enligt giltighetstiden
