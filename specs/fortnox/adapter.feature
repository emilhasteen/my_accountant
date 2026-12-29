# language: sv
Egenskap: Ett bolag kopplas till Fortnox och kan bara läsas

  Scenario: Emil kopplar ett bolag
    Givet ett bolag utan koppling
    När Emil ber om en koppling, godkänner i Fortnox och bekräftar i Claude
    Så är bolaget kopplat
    Och visar kopplingen bolagets namn i Fortnox

  Scenario: En koppling används inte förrän den är bekräftad
    Givet att Emil har godkänt i Fortnox men inte bekräftat i Claude
    När något ska läsas från Fortnox
    Så blir felet "NOT_CONNECTED"

  Scenario: Fel bolag valdes i Fortnox
    Givet ett bolag med ett organisationsnummer i sina uppgifter
    Och att ett bolag med ett annat nummer godkändes i Fortnox
    När Emil bekräftar kopplingen
    Så blir felet "WRONG_COMPANY"

  Scenario: Ett personnummer visas aldrig
    Givet en enskild firma som har godkänts i Fortnox
    När kopplingen visas i Claude
    Så finns numret inte i svaret

  Scenario: En länk kan bara användas en gång
    Givet en länk som redan har använts
    När Fortnox skickar tillbaka webbläsaren med samma state igen
    Så ändras inget

  Scenario: Länken slutar gälla
    Givet en länk som skapades för 16 minuter sedan
    När Fortnox skickar tillbaka webbläsaren
    Så ändras inget
    Och säger sidan att Emil behöver be om en ny länk

  Scenario: Samma bolag i Fortnox kopplas inte två gånger
    Givet att tenant A är kopplad till ett bolag i Fortnox
    När tenant B försöker koppla samma bolag
    Så blir felet "ALREADY_CONNECTED" utan att tenant A nämns

  Scenario: En läsare kan inte koppla
    Givet en användare med rollen läsare
    När användaren ber om en koppling
    Så blir felet "READ_ONLY"

  # ADR 0018
  Scenariomall: Klienten vägrar allt utom läsning
    Givet en klient för ett kopplat bolag
    När ett anrop med "<metod>" försöker nå Fortnox API
    Så stoppas anropet innan det lämnar appen

    Exempel:
      | metod  |
      | POST   |
      | PUT    |
      | PATCH  |
      | DELETE |

  Scenario: Klienten når bara Fortnox API
    Givet en klient för ett kopplat bolag
    När Fortnox svarar med en omdirigering till en annan adress
    Så följs den inte

  Scenario: Inloggningen når bara inloggningsadressen
    Givet en token som har gått ut
    När en ny hämtas
    Så går anropet till Fortnox inloggning och inte till dess API

  Scenario: Fler än 25 anrop på 5 sekunder köas
    Givet 30 anrop för samma bolag inom en sekund
    När de skickas
    Så skickas högst 25 inom de första 5 sekunderna och resten köas

  Scenario: Godkännandet har tagits bort i Fortnox
    Givet ett kopplat bolag vars godkännande har tagits bort i Fortnox
    När något ska läsas från Fortnox
    Så blir felet "CONSENT_REVOKED" som säger att bolaget behöver kopplas igen

  Scenario: Nycklarna till Fortnox saknas på servern
    Givet en server utan nycklar till Fortnox
    När appen startar
    Så fungerar allt utom verktygen för Fortnox
