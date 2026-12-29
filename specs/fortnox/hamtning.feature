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

  Scenario: Inget hämtas av sig självt
    Givet en kopia som hämtades för tre dagar sedan
    När Emil frågar om ett saldo eller exporterar en SIE-fil
    Så görs inget anrop till Fortnox
    Och visar svaret när kopian hämtades

  Scenario: En hämtning gäller bara ett bolag
    Givet tenant A och tenant B som båda är kopplade till Fortnox
    När Emil ber om en hämtning i tenant A
    Så hämtas bara tenant A
