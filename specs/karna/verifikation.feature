# language: sv
Egenskap: Kärnan accepterar bara balanserade verifikationer

  Bakgrund:
    Givet ett underlag med id "U-1"

  Scenario: En balanserad verifikation godkänns
    Givet ett utkast "Kontorsmaterial" daterat "2026-03-14" med raderna
      | konto | debet  | kredit |
      | 6110  | 400,00 |        |
      | 2641  | 100,00 |        |
      | 1930  |        | 500,00 |
    När kärnan validerar utkastet
    Så godkänns verifikationen

  Scenario: Obalans underkänns med differensen
    Givet ett utkast "Kontorsmaterial" daterat "2026-03-14" med raderna
      | konto | debet  | kredit |
      | 6110  | 400,00 |        |
      | 1930  |        | 387,50 |
    När kärnan validerar utkastet
    Så underkänns det med felet "UNBALANCED" och meddelandet "obalans 12,50 kr"

  # BFL 5 kap. 7 §: verifikationen ska ange vad affärshändelsen avser
  Scenario: En verifikation utan beskrivning underkänns
    Givet ett balanserat utkast utan beskrivning
    När kärnan validerar utkastet
    Så underkänns det med felet "MISSING_DESCRIPTION"

  Scenario: En verifikation utan underlag underkänns
    Givet ett balanserat utkast utan underlag
    När kärnan validerar utkastet
    Så underkänns det med felet "MISSING_SOURCE"

  Scenario: En rad med både debet och kredit underkänns
    Givet ett utkast med en rad som har både debet och kredit
    När kärnan validerar utkastet
    Så underkänns det med felet "BOTH_DEBIT_AND_CREDIT"
