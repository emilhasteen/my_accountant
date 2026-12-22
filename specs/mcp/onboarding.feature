# language: sv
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

  Scenario: Bekräftade uppgifter sparas som en ny version
    Givet en påbörjad onboarding där alla obligatoriska uppgifter har ett värde
    När Emil bekräftar uppgifterna
    Så har företagsprofilen en ny version med dem

  Scenario: Ett bolag utan Fortnox kan inte läggas till
    Givet ett bolag som inte är kopplat till Fortnox
    När onboardingen startas
    Så underkänns den med felet "FORTNOX_NOT_CONNECTED"
    Och inget sparas

  Scenario: Onboardingen kan köras igen när momsperioden ändras
    Givet ett bolag med kvartalsmoms i företagsprofilen
    När månadsmoms från "2027-07-01" bekräftas i en ny onboarding
    Så gäller kvartalsmoms till och med "2027-06-30" och månadsmoms därefter

  Scenario: Onboardingen skriver inget till Fortnox
    Givet ett bolag som är kopplat till Fortnox
    När onboardingen genomförs och bekräftas
    Så har inget skrivande anrop gjorts mot Fortnox
