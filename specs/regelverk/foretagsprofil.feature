# language: sv
Egenskap: Företagsprofilen har en fast mall

  Scenario: Ett aktiebolags profil har de obligatoriska fälten
    Givet mallen i "regelverk/foretagsprofil.md"
    När en exempelprofil för ett aktiebolag valideras
    Så finns bolagsform, organisationsnummer, räkenskapsår, bokföringsmetod och momsperiod

  Scenario: En enskild firma har kalenderår som räkenskapsår
    Givet en exempelprofil för en enskild firma med brutet räkenskapsår
    När den valideras
    Så underkänns den med hänvisning till bokföringslagen
