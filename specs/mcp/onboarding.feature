# language: sv
# Utkast. Kompletteras när de öppna frågorna är besvarade.
Egenskap: Ett nytt bolag får sina uppgifter bekräftade

  Scenario: Uppgifter från Fortnox visas med källa
    Givet ett bolag vars räkenskapsår finns i Fortnox
    När onboardingen startas
    Så visas räkenskapsåret med källan "Fortnox"

  Scenario: En uppgift som saknas blir en fråga
    Givet ett bolag vars momsperiod inte går att hämta från Fortnox
    När onboardingen startas
    Så frågar Claude om momsperioden är månad, kvartal eller år
    Och inget värde är förvalt

  Scenario: Inget sparas innan Emil har bekräftat
    Givet en påbörjad onboarding
    När uppgifterna inte har bekräftats
    Så är företagsprofilen oförändrad
