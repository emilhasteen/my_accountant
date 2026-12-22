# language: sv
Egenskap: Claude ansluter till ett bolag och använder dess verktyg

  Bakgrund:
    Givet att Emil är ansvarig i bolag A

  Scenario: Claude ser vilket bolag chatten gäller
    Givet att Claude är ansluten till bolag A som Emil
    När verktyget "vilket_bolag" anropas
    Så innehåller svaret bolagets namn och rollen "ansvarig"

  Scenario: Utan inloggning visas vägen till inloggningen
    När någon ansluter till bolag A utan token
    Så blir svaret 401
    Och svaret pekar på metadata som anger inloggningstjänsten

  Scenario: En token för ett annat bolag duger inte
    När någon ansluter till bolag A med en token för bolag B
    Så blir svaret 401

  Scenario: Den som saknar roll får veta sitt id
    Givet att Claude är ansluten till bolag A som en användare utan roll
    När verktyget "vilket_bolag" anropas
    Så blir det ett verktygsfel med koden "NOT_A_MEMBER"
    Och felet innehåller användarens id

  Abstrakt Scenario: Båda versionerna av protokollet fungerar
    Givet att Claude är ansluten till bolag A med protokollet "<version>"
    När verktyget "vilket_bolag" anropas
    Så innehåller svaret bolagets namn och rollen "ansvarig"

    Exempel:
      | version    |
      | 2025-11-25 |
      | 2026-07-28 |

  Scenario: Ett skrivande verktyg som görs om ändrar en gång
    Givet ett skrivande verktyg i en egen fil
    När det anropas två gånger med samma anrop_id
    Så är det utfört en gång
    Och båda svaren är lika

  Scenario: En läsare kan inte skriva via Claude
    Givet ett skrivande verktyg i en egen fil
    Och att Claude är ansluten till bolag A som en läsare
    När det skrivande verktyget anropas
    Så blir det ett verktygsfel med koden "READ_ONLY"

  Scenario: Verktygen tar inget tenant-id
    Givet listan över MCP-verktyg
    När parametrarna granskas
    Så har inget verktyg en parameter för tenant
    Och varje skrivande verktyg har parametern "anrop_id"
