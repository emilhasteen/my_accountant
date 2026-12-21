# language: sv
# Utkast.
Egenskap: Bara konton i kontoplanen kan användas

  Scenario: Ett okänt konto underkänns
    Givet räkenskapsårets kontoplan utan kontot 1999
    När en verifikation med kontot 1999 valideras
    Så underkänns den med felet "UNKNOWN_ACCOUNT"
