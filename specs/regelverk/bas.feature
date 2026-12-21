# language: sv
Egenskap: BAS-kontoplanen finns som versionerad data

  Scenario: Varje konto har nummer, namn och klass
    Givet kontoplanen i "regelverk/bas"
    När den läses
    Så har varje rad ett fyrsiffrigt kontonummer, ett namn och en klass 1 till 8
    Och förekommer inget kontonummer två gånger

  Scenario: Kontots klass är dess första siffra
    Givet kontot 1930
    Så är dess klass 1
