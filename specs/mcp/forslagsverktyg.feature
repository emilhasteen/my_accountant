# language: sv
# Utkast.
Egenskap: Inget bokförs utan godkännande

  Scenario: Ett förslag utan godkännande stannar
    Givet ett förslag från agenten
    När det inte har godkänts
    Så finns ingen outbox-rad för det

  # BFL 5 kap. 11 §
  Scenario: Ett godkänt förslag har full behandlingshistorik
    Givet ett förslag som Emil godkänner
    När det sparas
    Så finns modell, promptversion, indata-hash, verktygsanrop och godkännare
