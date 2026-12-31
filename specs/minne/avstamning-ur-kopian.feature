# language: sv
Egenskap: Avstämningen använder bokföringen som är hämtad från Fortnox

  Scenario: Det räcker att lägga in kontoutdraget
    Givet att bokföringen är hämtad "2027-02-05" med ingående balans "1 000,00" på 1930
    Och att 1930 har raden "A1 Hyra" på "-250,00" den "2027-01-19"
    När kontoutdraget för januari läggs in med samma hyra och utgående saldo "750,00"
    Så är statusen "BALANCED" och bokföringens saldo "750,00"

  Scenario: En rad som saknas i banken visas med sitt verifikationsnummer
    Givet att bokföringen är hämtad "2027-02-05" med ingående balans "1 000,00" på 1930
    Och att 1930 har raden "A1 Hyra" på "-250,00" den "2027-01-19"
    När kontoutdraget för januari läggs in utan rader och med utgående saldo "1 000,00"
    Så är statusen "DIFFERS" och raden "A1 Hyra" finns bara i bokföringen

  Scenario: Dagar efter hämtningen är okända
    Givet att bokföringen är hämtad "2027-01-20" med ingående balans "1 000,00" på 1930
    När avstämningen för januari visas
    Så saknas bokföringen för "2027-01-21" till "2027-01-31"

  Scenario: Det nya året har ännu ingen ingående balans i Fortnox
    Givet att 2026 har ingående balans "400,00" och rader på "600,00" på 1930
    Och att 2027 saknar ingående balanser i Fortnox
    När avstämningen för januari visas
    Så börjar bokföringen på "1 000,00", räknat från förra året

  Scenario: Det första året i Fortnox börjar på noll
    Givet att 2027 är det första året i Fortnox och saknar ingående balanser
    När avstämningen för januari visas
    Så börjar bokföringen på "0,00", och svaret säger att det är första året

  Scenario: En ny hämtning gör godkännandet inaktuellt
    Givet en godkänd avstämning av 1930 för januari ur kopian
    När en ny hämtning har en rad till på 1930 i januari
    Så är statusen "CHANGED"

  Scenario: Huvudboken behövs inte när den redan är hämtad
    Givet att bokföringen är hämtad "2027-02-05" med ingående balans "1 000,00" på 1930
    När huvudboken för 1930 läggs in som fil för januari
    Så nekas det med felet "ALREADY_FETCHED"

  Scenario: Ett bolag utan hämtad bokföring lägger in huvudboken som förut
    Givet ett bolag vars bokföring aldrig har hämtats
    När huvudboken för 1930 läggs in som fil för januari
    Så används den i avstämningen
