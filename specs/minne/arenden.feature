# language: sv
# Utkast. Kompletteras när de öppna frågorna är besvarade.
Egenskap: Ärenden sparas med metadata och går att hitta igen

  Bakgrund:
    Givet att tenant A har klistrat in texten
      """
      Konto 2440 har en skuld på 12 500 kr till Kontorsbolaget som ingen känner igen.
      Kvittot för hotellet i Malmö saknas.
      """

  Scenario: En text blir flera ärenden som pekar på sin källa
    När texten delas upp i ett ärende per mening
    Så finns två öppna ärenden
    Och pekar varje ärende på sin mening i texten
    Och är den inklistrade texten oförändrad

  Scenario: Text som inget ärende täcker redovisas
    När bara den första meningen görs till ett ärende
    Så redovisas "Kvittot för hotellet i Malmö saknas." som otäckt

  Scenario: Ett belopp som inte står i texten underkänns
    När den första meningen görs till ett ärende med beloppet "15 200,00"
    Så underkänns det med felet "NOT_IN_SOURCE"
    Och sparas inget ärende

  Scenario: Ett ärende hittas trots felstavning
    Givet ett ärende för den första meningen med motparten "Kontorsbolaget"
    När tenant A söker efter "kontorsbolagt"
    Så är ärendet en av träffarna

  # BFL 1 kap. 2 § 9 c och 7 kap. 2 §
  Scenario: Ett stängt ärende finns kvar med sin historik
    Givet ett ärende med anteckningen "Fakturan betalades två gånger"
    När ärendet stängs
    Så hittas det fortfarande med status "klart"
    Och finns anteckningen kvar i historiken

  Scenario: Ärenden delas aldrig mellan bolag
    Givet ett ärende för den första meningen
    När tenant B söker efter "Kontorsbolaget"
    Så får den inga träffar
