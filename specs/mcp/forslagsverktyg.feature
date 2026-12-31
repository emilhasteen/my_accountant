# language: sv
# Utkast.
Egenskap: Inget bokförs utan godkännande

  Scenario: Ett förslag utan godkännande stannar
    Givet ett förslag från agenten
    När det inte har godkänts
    Så finns ingen outbox-rad för det

  # ADR 0020
  Scenario: Emil ser hela konteringen innan han godkänner
    Givet ett förslag från agenten
    När det visas för Emil
    Så visar svaret konto, kontonamn, debet och kredit för varje rad, och summan

  # BFL 5 kap. 11 §
  Scenario: Ett godkänt förslag har full behandlingshistorik
    Givet ett förslag som Emil godkänner
    När det sparas
    Så finns modell, promptversion, indata-hash, verktygsanrop och godkännare

  Scenario: Ett godkännande ångras före exporten
    Givet ett godkänt förslag som inte har exporterats
    När Emil ångrar godkännandet
    Så följer verifikationen inte med i nästa export
    Och det syns vem som ångrade och när

  Scenario: Ett exporterat förslag kan inte ångras
    Givet ett godkänt förslag som har exporterats
    När Emil ångrar godkännandet
    Så nekas det och svaret säger att verifikationen redan är exporterad
