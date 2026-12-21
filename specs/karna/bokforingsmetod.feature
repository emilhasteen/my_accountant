# language: sv
# Utkast. BFL 5 kap. 2 § tredje stycket
Egenskap: Kontantmetodens bokslut bokar upp obetalda poster

  Scenario: Obetald leverantörsfaktura bokas upp vid årets slut
    Givet ett räkenskapsår med kontantmetoden och en obetald leverantörsfaktura på "1 000,00"
    När årets uppbokning görs
    Så finns en verifikation som bokar upp skulden
    Och finns inga obetalda poster obokade

  Scenario: Varning när nettoomsättningen passerar gränsen
    Givet ett räkenskapsår med kontantmetoden och nettoomsättningen "3 100 000,00"
    När metoden kontrolleras
    Så varnar kärnan med hänvisning till "BFL 5 kap. 2 §"
