# language: sv
Egenskap: Organisationsnumret kan läggas in efter de andra uppgifterna

  Scenario: Kalendern fungerar utan organisationsnummer
    Givet en enskild firma utan uppgifter
    När alla obligatoriska uppgifter utom organisationsnumret föreslås och godkänns
    Så visar kalendern bolagets frister

  Scenario: Ett personnummer tas inte emot via Claude
    Givet en enskild firma med uppgifter
    När organisationsnumret föreslås
    Så nekas det med felet "NOT_VIA_CLAUDE" och inget sparas
    Och felet säger hur numret läggs in men upprepar det inte

  Scenario: Ett aktiebolags nummer läggs in via Claude
    Givet ett aktiebolag med uppgifter men utan organisationsnummer
    När organisationsnumret föreslås och godkänns
    Så visas numret bland bolagets uppgifter

  Scenario: Numret läggs in på servern
    Givet en enskild firma med uppgifter men utan organisationsnummer
    När Emil skriver in numret två gånger på servern
    Så har företagsprofilen en ny version med numret
    Och numret syns varken i utskriften eller i loggen

  Scenario: Ett felskrivet nummer sparas inte
    Givet en enskild firma med uppgifter men utan organisationsnummer
    När Emil skriver in ett nummer med fel kontrollsiffra
    Så säger kommandot att numret är fel och inget sparas

  Scenario: Claude får bara veta att numret finns
    Givet en enskild firma med inlagt nummer
    När bolagets uppgifter visas
    Så säger svaret att numret är inlagt, utan att visa det
