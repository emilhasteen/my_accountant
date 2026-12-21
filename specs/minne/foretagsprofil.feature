# language: sv
# Utkast.
Egenskap: Profilen ändras bara genom godkända förslag

  Scenario: Ett förslag till ändring påverkar inte agenten innan godkännande
    Givet en profil i version 3
    När agenten föreslår en ändring
    Så läser agenten fortfarande version 3
    Och när Emil godkänner läser agenten version 4
