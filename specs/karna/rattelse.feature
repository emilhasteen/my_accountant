# language: sv
# BFL 5 kap. 5 §
Egenskap: Rättelser görs med nya verifikationer

  Scenario: En omvänd verifikation nollställer originalet
    Givet en journal med verifikationen "V1" som debiterar 6110 och krediterar 1930 med "500,00"
    När "V1" rättas med orsaken "fel konto"
    Så finns både "V1" och rättelsen i journalen
    Och pekar rättelsen på "V1"
    Och går rättelsen att hitta från "V1"
    Och är saldot på 6110 och 1930 noll

  Scenario: Rättelsen visar vem som gjorde den och när
    Givet en journal med verifikationen "V1"
    När "Emil" rättar "V1" den 2026-04-02 med orsaken "fel konto"
    Så anger rättelsen att "Emil" gjorde den 2026-04-02
    Och är rättelsens beskrivning "Rättelse av V1: fel konto"

  Scenario: En verifikation kan inte omvändas två gånger
    Givet en journal med verifikationen "V1" som redan är rättad
    När "V1" rättas igen
    Så avvisas rättelsen och journalen är oförändrad

  Scenario: En ersättning utan omvändning avvisas
    Givet en journal med verifikationen "V1"
    När bara ersättningen för "V1" läggs in
    Så avvisas rättelsen och journalen är oförändrad

  Scenario: Journalen kan inte ändras
    Givet en journal med verifikationen "V1"
    När någon försöker ta bort eller ändra "V1"
    Så finns det inget sätt att göra det

  Scenario: Rättelse till rätt konto
    Givet en journal med verifikationen "V1" som debiterar 6110 och krediterar 1930 med "500,00"
    När "V1" rättas till konto 6250 med orsaken "porto, inte kontorsmaterial"
    Så är saldot på 6110 noll och saldot på 6250 "500,00"
