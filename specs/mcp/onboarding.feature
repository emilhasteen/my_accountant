# language: sv
Egenskap: Ett bolags uppgifter läggs in och ändras via Claude

  Scenario: Ett nytt bolag får en fråga för varje obligatorisk uppgift
    Givet ett bolag utan företagsprofil
    När bolagets uppgifter visas
    Så finns en fråga för varje obligatorisk uppgift i mallen
    Och inget värde är förvalt

  Scenario: Onboardingen fungerar utan Fortnox
    Givet ett bolag som inte är kopplat till Fortnox
    När alla obligatoriska uppgifter föreslås och godkänns
    Så har företagsprofilen en första version med dem

  Scenario: Inget gäller innan Emil har godkänt
    Givet ett förslag på bolagets uppgifter
    När det inte har godkänts
    Så är företagsprofilen oförändrad

  Scenario: Ett förslag utan en obligatorisk uppgift godkänns inte
    Givet ett bolag utan företagsprofil
    När alla obligatoriska uppgifter utom momsperioden föreslås och godkänns
    Så underkänns det med momsperioden som saknad uppgift

  Scenario: En uppgift kan ändras senare från ett datum
    Givet ett bolag med kvartalsmoms i företagsprofilen
    När månadsmoms från "2027-07-01" föreslås och godkänns
    Så gäller kvartalsmoms till och med "2027-06-30" och månadsmoms därefter

  Scenario: En läsare kan inte ändra
    Givet en läsare i bolaget
    När läsaren föreslår en ändring
    Så nekas det med felet "READ_ONLY"

  Scenario: Uppgifterna syns bara för sitt bolag
    Givet att tenant A har en företagsprofil
    När tenant B visar sina uppgifter
    Så finns inget av tenant A:s värden i svaret
