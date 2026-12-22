# language: sv
Egenskap: API:t vet vem som anropar, för vilket bolag, och skriver bara en gång

  Bakgrund:
    Givet att Emil är ansvarig i bolag A
    Och att det finns ett bolag B där Emil inte har någon roll

  Scenario: En inloggad användare når sitt bolag
    När Emil frågar bolag A vem han är
    Så är svaret bolagets namn och rollen "ansvarig"

  Scenario: Utan inloggning visar svaret vägen till inloggningen
    När någon anropar bolag A utan token
    Så blir svaret 401
    Och svaret pekar på metadata som anger inloggningstjänsten

  Abstrakt Scenario: En token som inte duger avvisas
    När bolag A anropas med en token som <fel>
    Så blir svaret 401
    Och tokenen finns varken i svaret eller i loggen

    Exempel:
      | fel                               |
      | har gått ut                       |
      | är signerad med en annan nyckel   |
      | saknar signatur                   |
      | kommer från en annan utfärdare    |
      | är utfärdad för bolag B           |

  Scenario: Den som saknar roll i ett bolag kommer inte in
    När Emil anropar bolag B med en token för bolag B
    Så blir svaret 403 med felet "NOT_A_MEMBER"
    Och svaret är likadant för ett bolag som inte finns

  Scenario: En borttagen roll gäller direkt
    Givet att Emils roll i bolag A tas bort
    När Emil frågar bolag A vem han är
    Så blir svaret 403 med felet "NOT_A_MEMBER"

  Scenario: En läsare kan inte skriva
    Givet att Revisorn är läsare i bolag A
    När Revisorn skickar ett skrivande anrop
    Så blir svaret 403 med felet "READ_ONLY"
    Och inget är sparat

  Scenario: Samma anrop två gånger utförs en gång
    När Emil skickar samma skrivande anrop två gånger med nyckeln "k-1"
    Så är det utfört en gång
    Och båda svaren är lika

  Scenario: Samma anrop två gånger samtidigt utförs en gång
    När Emil skickar samma skrivande anrop två gånger samtidigt med nyckeln "k-1"
    Så är det utfört en gång
    Och båda svaren är lika

  Scenario: En använd nyckel med ett annat innehåll avvisas
    Givet att Emil har skickat ett skrivande anrop med nyckeln "k-1"
    När Emil skickar ett annat innehåll med nyckeln "k-1"
    Så blir svaret 422 med felet "IDEMPOTENCY_KEY_REUSED"
    Och det är utfört en gång

  Scenario: Ett skrivande anrop utan nyckel avvisas
    När Emil skickar ett skrivande anrop utan nyckel
    Så blir svaret 400 med felet "IDEMPOTENCY_KEY_MISSING"
    Och inget är sparat

  Scenario: Ett anrop som misslyckas kan göras om
    Givet ett skrivande anrop som misslyckas efter att ha sparat halva ändringen
    Så är inget sparat
    När Emil skickar det igen med samma nyckel och det lyckas
    Så är det utfört en gång

  Scenario: API:t startar inte utan inloggningstjänst
    Givet att inloggningstjänstens adress saknas i konfigurationen
    När API:t startas
    Så avbryts starten med ett fel som säger vad som saknas
