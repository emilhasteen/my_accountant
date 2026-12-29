# language: sv
Egenskap: Avstämningar sparas per bolag och period

  Scenario: Det syns vilket underlag som saknas
    Givet att kontoutdraget för 1930 är inläst för januari men inte huvudboken
    När avstämningen för januari visas
    Så är statusen "MISSING" och huvudboken för 1930 anges som saknad

  Scenario: Två utdrag för samma månad fogas ihop
    Givet kontoutdrag för 1930 för "2027-01-01" till "2027-01-15" och "2027-01-16" till "2027-01-31"
    Och att det första slutar på samma saldo som det andra börjar på
    När avstämningen för januari visas
    Så ingår raderna från båda

  Scenario: Ett nytt underlag gör godkännandet inaktuellt
    Givet en godkänd avstämning av 1930 för januari
    När ett nytt kontoutdrag för januari med ett annat slutsaldo läses in
    Så är statusen "CHANGED"
    Och det gamla utdraget finns kvar som en tidigare version

  Scenario: En oförklarad avvikelse kan inte godkännas
    Givet en avstämning av 2440 för januari med avvikelsen "1 250,00"
    När Emil godkänner den
    Så nekas det med felet "UNEXPLAINED_DIFFERENCE"

  Scenario: En förklarad avvikelse kan godkännas
    Givet en avstämning av 2440 för januari med avvikelsen "1 250,00" och en förklaring som pekar på ärende 12
    När Emil godkänner den
    Så är statusen "APPROVED"

  Scenario: Avstämningar syns bara i sitt eget bolag
    Givet en avstämning i tenant A
    När tenant B visar sina avstämningar
    Så är listan tom

  Scenario: Samma siffror igen ändrar inte godkännandet
    Givet en godkänd avstämning av 1930 för januari
    När samma kontoutdrag läses in en gång till
    Så är statusen "APPROVED"

  Scenario: Ett glapp mellan två utdrag anges
    Givet kontoutdrag för 1930 för "2027-01-01" till "2027-01-15" och "2027-01-20" till "2027-01-31"
    När avstämningen för januari visas
    Så är statusen "MISSING" och dagarna "2027-01-16" till "2027-01-19" anges som saknade

  Scenario: Siffror som har ändrats sedan de visades kan inte godkännas
    Givet att Emil har sett avstämningen av 1930 för januari
    Och att ett nytt kontoutdrag har lästs in sedan dess
    När Emil godkänner det han såg
    Så nekas det med felet "OUTDATED"

  Scenario: Ett kvartalskonto som avslutas får en sista avstämning
    Givet ett sparkonto på 1940 som stäms av varje kvartal och avslutas "2027-05-14"
    När det räknas fram vad som ska stämmas av varje månad under 2027
    Så ska 1940 stämmas av i mars och maj

  Scenario: Samma bokföringskonto kan inte stämmas av två gånger
    Givet ett bankkonto på 1930
    När ett bankkonto till läggs till på 1930
    Så nekas det med felet "ACCOUNT_TAKEN"
