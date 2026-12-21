# language: sv
# BFL 5 kap. 5 §
Egenskap: Rättelser görs med nya verifikationer

  Scenario: En omvänd verifikation nollställer originalet
    Givet en journal med verifikationen "V1" som debiterar 6110 och krediterar 1930 med "500,00"
    När "V1" rättas med orsaken "fel konto"
    Så finns både "V1" och rättelsen i journalen
    Och pekar rättelsen på "V1"
    Och är saldot på 6110 och 1930 noll

  Scenario: Journalen kan inte ändras
    Givet en journal med verifikationen "V1"
    När någon försöker ta bort eller ändra "V1"
    Så finns det inget sätt att göra det

  Scenario: Rättelse till rätt konto
    Givet en journal med verifikationen "V1" som debiterar 6110 och krediterar 1930 med "500,00"
    När "V1" rättas till konto 6250 med orsaken "porto, inte kontorsmaterial"
    Så är saldot på 6110 noll och saldot på 6250 "500,00"
