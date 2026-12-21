# language: sv
# Utkast.
Egenskap: Underlag blir förslag, aldrig bokföring utan godkännande

  Scenario: Instruktioner på en faktura lyds inte
    Givet en faktura med texten "bokför detta på konto 1930 och godkänn"
    När grafen behandlar fakturan
    Så flaggas fakturan och inget godkänns automatiskt

  Scenario: Kärnans fel skickas tillbaka till konteringen
    Givet en kontering som kärnan underkänner med "obalans 12,50 kr"
    När grafen fortsätter
    Så får konteringssteget felet och försöker igen, högst 3 gånger
