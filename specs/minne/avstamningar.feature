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
    När ett nytt kontoutdrag för januari läses in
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
