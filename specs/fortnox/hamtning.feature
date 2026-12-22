# language: sv
# Utkast.
Egenskap: Kopian innehåller det som är bokfört i Fortnox

  Scenario: Bokföring som gjorts direkt i Fortnox hämtas
    Givet verifikationen "L5" som bokförts direkt i Fortnox
    När hämtningen körs
    Så finns "L5" i kopian

  Scenario: En avbruten hämtning lämnar kopian orörd
    Givet en kopia från i går
    När hämtningen avbryts halvvägs
    Så är kopian från i går oförändrad
