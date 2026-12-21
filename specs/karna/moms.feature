# language: sv
# Utkast.
Egenskap: Kärnan kontrollerar momsen

  Scenario: Momskonto kräver momsunderlag
    Givet ett utkast med kontot 2641 men utan momsunderlag
    När kärnan validerar utkastet
    Så underkänns det med meddelandet "konto 2641 kräver momsunderlag"

  Scenario: Fel momssats flaggas
    Givet ett inköp på "125,00" brutto med 25 % moms bokat som "20,00" i moms
    När kärnan validerar utkastet
    Så underkänns det med felet "VAT_MISMATCH" och förväntad moms "25,00"
