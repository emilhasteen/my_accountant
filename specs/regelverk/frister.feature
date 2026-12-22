# language: sv
# Utkast. Kompletteras med ett scenario per frist när urvalet är bestämt.
Egenskap: Frister finns som parametrar med källa

  Scenario: Varje frist har källa och villkor
    Givet regelfilen "regelverk/frister.md"
    När fristerna läses
    Så har varje frist en källa, ett villkor för när den gäller och minst en parameter
