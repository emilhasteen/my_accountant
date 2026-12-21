# language: sv
# Utkast.
Egenskap: Liknande verifikationer hittas bara inom tenanten

  Scenario: Sökningen stannar inom tenanten
    Givet liknande verifikationer hos tenant A och tenant B
    När tenant A söker efter liknande
    Så får den bara träffar från tenant A
