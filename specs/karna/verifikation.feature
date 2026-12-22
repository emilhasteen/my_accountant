# language: sv
Egenskap: Kärnan accepterar bara balanserade verifikationer

  Bakgrund:
    Givet ett underlag med id "U-1"
    Och motparten "Pappershandeln AB"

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

  # BFL 5 kap. 7 §: verifikationen ska ange vilken motpart den berör
  Scenario: En verifikation utan motpart underkänns
    Givet ett balanserat utkast utan motpart
    När kärnan validerar utkastet
    Så underkänns det med felet "MISSING_COUNTERPARTY"

  # BFL 5 kap. 8 §: uppgiften får utelämnas i vissa fall
  Scenario: En verifikation utan motpart godkänns när skälet anges
    Givet ett balanserat utkast utan motpart med skälet "Avskrivning, ingen motpart"
    När kärnan validerar utkastet
    Så godkänns verifikationen

  Scenario: En rad utan belopp underkänns
    Givet ett balanserat utkast med en extra rad utan belopp
    När kärnan validerar utkastet
    Så underkänns det med felet "ZERO_ROW"

  Scenario: En verifikation utan underlag underkänns
    Givet ett balanserat utkast utan underlag
    När kärnan validerar utkastet
    Så underkänns det med felet "MISSING_SOURCE"

  Scenario: Ett underlag med tomt id underkänns
    Givet ett balanserat utkast där ett underlag har tomt id
    När kärnan validerar utkastet
    Så underkänns det med felet "MISSING_SOURCE"

  Scenario: En rad med både debet och kredit underkänns
    Givet ett utkast med en rad som har både debet och kredit
    När kärnan validerar utkastet
    Så underkänns det med felet "BOTH_DEBIT_AND_CREDIT"
