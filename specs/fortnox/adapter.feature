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

  # ADR 0018
  Scenariomall: Klienten vägrar allt utom läsning
    Givet en klient för en tenant
    När ett anrop med "<metod>" försöker nå Fortnox API
    Så stoppas anropet innan det lämnar appen

    Exempel:
      | metod  |
      | POST   |
      | PUT    |
      | PATCH  |
      | DELETE |

  Scenario: Inloggningen når bara inloggningsadressen
    Givet en token som har gått ut
    När den förnyas
    Så går anropet till Fortnox inloggning och inte till dess API
