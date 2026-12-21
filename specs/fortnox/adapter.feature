# language: sv
# Utkast.
Egenskap: Fortnox-anrop håller hastighetsgränsen

  Scenario: Fler än 25 anrop på 5 sekunder köas
    Givet 30 anrop för samma tenant inom en sekund
    När de skickas
    Så skickas högst 25 inom de första 5 sekunderna och resten köas

  Scenario: Kärnan ser inte Fortnox datamodell
    Givet en verifikation från Fortnox
    När den läses in
    Så är den översatt till kärnans typ Voucher
