# language: sv
# Utkast.
Egenskap: Evals stoppar försämringar

  Scenario: Sänkt träffsäkerhet stoppar merge
    Givet en ändring som sänker träffsäkerheten på konto från 96 % till 93 %
    När evals körs i CI
    Så är grinden röd
