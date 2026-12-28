# language: sv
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

  Scenario: Text tolkad ur en fil anger filens namn men inte filen
    Givet text som är tolkad ur filen "reskontra.xlsx"
    När texten sparas och delas upp
    Så visar varje ärende att källan är "reskontra.xlsx"
    Och finns ingen kopia av filen i ärendebanken

  Scenario: Ärenden kan peka på varandra
    Givet två ärenden för tenant A
    När det första kopplas till det andra
    Så visar båda ärendena kopplingen

  Scenario: Varje ändring ger en ny version och den gamla finns kvar
    Givet ett ärende med titeln "hej"
    När titeln ändras till "hoj"
    Så har ärendet två versioner med var sin tidpunkt
    Och är titeln "hej" i version 1 och "hoj" i version 2

  Scenario: Ett ärende hittas på text som har ersatts
    Givet ett ärende med titeln "Hyrbilen"
    När titeln ändras till "Resan"
    Och tenant A söker efter "hyrbilen"
    Så är ärendet en av träffarna

  Abstrakt Scenario: Inte ens databasens ägare kan ta bort något ur ett ärende
    Givet ett ärende med anteckningen "Fakturan betalades två gånger"
    När databasens ägare försöker <åtgärd> <tabell>
    Så vägrar databasen

    Exempel:
      | åtgärd | tabell       |
      | ändra  | case_events  |
      | radera | case_events  |
      | tömma  | case_events  |
      | ändra  | case_intakes |
      | radera | case_intakes |
      | tömma  | case_intakes |
      | ändra  | cases        |
      | radera | cases        |
      | tömma  | cases        |
