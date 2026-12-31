# language: sv
Egenskap: Varje chatt väljer sitt bolag och servern nekar anrop utan val

  Bakgrund:
    Givet att Emil är ansvarig i "Exempel Bygg AB" och "Exempel Konsult"
    Och att Claude är ansluten till den gemensamma adressen som Emil

  Scenario: Bolaget väljs med sitt namn
    När bolaget "exempel bygg ab" väljs
    Så innehåller svaret namnet "Exempel Bygg AB", rollen "ansvarig" och en bolagskod
    Och bolagskoden innehåller "exempel-bygg"

  Scenario: Utan kod går inget att läsa
    När ärendena söks utan bolagskod
    Så nekas anropet

  Scenario: Koden avgör vilket bolag som läses
    Givet ett ärende i vart och ett av bolagen
    Och att "Exempel Bygg AB" är valt
    När ärendena söks med koden
    Så visas bara ärendet i "Exempel Bygg AB"
    Och svaret anger bolaget "Exempel Bygg AB"

  Scenario: Två chattar arbetar med olika bolag samtidigt
    Givet att en chatt har valt "Exempel Bygg AB"
    Och att en annan chatt sedan har valt "Exempel Konsult"
    När den första chatten lägger in en text med sin kod
    Så finns texten bara i "Exempel Bygg AB"

  Scenario: Ett namn som bara liknar väljer inget
    När bolaget "Exempel" väljs
    Så blir det ett verktygsfel med koden "UNKNOWN_COMPANY"
    Och felet räknar upp Emils två bolag

  Scenario: Två bolag med samma namn väljs inte
    Givet att Emil är ansvarig i ännu ett bolag som heter "Exempel Konsult"
    När bolaget "Exempel Konsult" väljs
    Så blir det ett verktygsfel med koden "AMBIGUOUS_COMPANY"

  Scenario: Ett bolag utan roll röjs inte
    Givet bolaget "Hemliga AB", där Emil inte har någon roll
    När bolaget "Hemliga AB" väljs
    Så blir det ett verktygsfel med koden "UNKNOWN_COMPANY"
    Och felet är likadant som för ett bolag som inte finns

  Scenario: En påhittad kod duger inte
    När ärendena söks med koden "exempel-bygg-aaaaaaaa"
    Så blir det ett verktygsfel med koden "UNKNOWN_COMPANY_KEY"

  Scenario: Någon annans kod duger inte
    Givet att Revisorn är läsare i "Exempel Bygg AB" och har valt det
    När Emil söker ärendena med Revisorns kod
    Så blir det ett verktygsfel med koden "UNKNOWN_COMPANY_KEY"

  Scenario: En gammal kod måste bekräftas
    Givet att "Exempel Bygg AB" valdes för 25 timmar sedan
    När en text läggs in med koden
    Så blir det ett verktygsfel med koden "COMPANY_KEY_EXPIRED"
    Och felet anger bolaget "Exempel Bygg AB"
    Och inget är sparat

  Scenario: En borttagen roll gäller direkt
    Givet att "Exempel Bygg AB" är valt
    Och att Emils roll i "Exempel Bygg AB" sedan har tagits bort
    När ärendena söks med koden
    Så blir det ett verktygsfel med koden "NOT_A_MEMBER"

  Scenario: En läsare får välja men inte ändra
    Givet att Revisorn är läsare i "Exempel Bygg AB" och har valt det
    När Revisorn lägger in en text med koden
    Så blir det ett verktygsfel med koden "READ_ONLY"

  Scenario: Samma val två gånger ger samma kod
    När bolaget "Exempel Bygg AB" väljs två gånger med samma anrop_id
    Så är båda svaren lika

  Scenario: Kalendern för alla bolag behöver inget val
    När alla kalendrar visas utan bolagskod
    Så finns båda bolagen i svaret

  Scenario: Med kod klarmarkeras bara rader i det valda bolaget
    Givet att "Exempel Bygg AB" är valt
    När en rad i "Exempel Konsult" klarmarkeras med koden
    Så säger svaret att raden inte finns och inget är ändrat

  Scenario: Varje verktyg för ett bolag kräver kod
    Givet listan över verktyg på den gemensamma adressen
    När parametrarna granskas
    Så kräver alla verktyg "bolagskod" utom de som är undantagna i specen
    Och inget verktyg har en parameter för tenant

  Scenario: API:t godtar inte den gemensamma inloggningen utan kod
    Givet att "Exempel Konsult" är valt
    När API:t för "Exempel Bygg AB" anropas med den gemensamma inloggningen
    Så nekas anropet både utan kod och med koden för "Exempel Konsult"
