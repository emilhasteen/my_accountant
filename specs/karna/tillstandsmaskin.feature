# language: sv
# Utkast.
Egenskap: Invarianterna håller för slumpade sekvenser

  Scenario: Invarianterna efter varje steg
    Givet en slumpad sekvens av öppna år, bokföra, rätta, låsa period och bokslut
    När sekvensen körs
    Så är debet lika med kredit i varje verifikation
    Och är summan av alla saldon noll
    Och har ingen låst period ändrats
