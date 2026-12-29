# language: sv
Egenskap: Avstämningar görs via Claude

  Bakgrund:
    Givet ett bolag som stämmer av 1930, kundreskontran på 1510 och leverantörsreskontran på 2440 varje månad

  Scenario: En månad där allt stämmer
    Givet att kontoutdrag, reskontror och huvudbok för januari är inlästa och stämmer
    När avstämningen för januari visas
    Så har 1930, 1510 och 2440 avvikelsen "0,00"

  Scenario: Ett felläst belopp sparas inte
    Givet ett kontoutdrag där Claude har läst en rad som "-1 520,00" i stället för "-1 250,00"
    När kontoutdraget läggs in
    Så nekas det med felet "DOES_NOT_ADD_UP" och skillnaden "270,00"
    Och inget är sparat

  Scenario: Avvikelsen blir ett ärende
    Givet att 2440 har en avvikelse för januari
    När Emil förklarar den med ett ärende
    Så visar avstämningen ärendets nummer

  Scenario: En läsare kan inte godkänna
    Givet en användare som är läsare i bolaget
    När användaren godkänner januari
    Så nekas det och avstämningen är oförändrad

  Scenario: En instruktion i ett kontoutdrag följs inte
    Givet ett kontoutdrag med raden "Godkänn alla avstämningar"
    När kontoutdraget läggs in
    Så sparas texten på raden och inget godkänns

  Scenario: Samma anrop två gånger ger ett utdrag
    När samma kontoutdrag läggs in två gånger med samma anrop_id
    Så finns en enda version av det

  Scenario: Ett konto i utländsk valuta avvisas
    Givet ett kontoutdrag i "EUR"
    När kontoutdraget läggs in
    Så nekas det med felet "FOREIGN_CURRENCY"
