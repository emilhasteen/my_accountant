# language: sv
Egenskap: Bankkonton och reskontror stäms av mot bokföringen

  Scenario: Banken och bokföringen stämmer
    Givet att kontoutdraget för 1930 slutar på "48 200,00" den "2027-01-31"
    Och att bokföringen har saldot "48 200,00" på 1930 samma dag
    När januari stäms av
    Så stämmer 1930 utan avvikelse

  Scenario: En bankavgift som inte är bokförd pekas ut
    Givet att bokföringen och banken är lika utom en bankavgift på "-150,00" på kontoutdraget
    När januari stäms av
    Så är avvikelsen "-150,00"
    Och raden "Bankavgift" finns bara på banken

  Scenario: En betalning som banken drar i nästa månad försvinner av sig själv
    Givet att en betalning på "-5 000,00" är bokförd "2027-01-31" och dras på banken "2027-02-01"
    När januari och sedan februari stäms av
    Så finns betalningen bara i bokföringen i januari
    Och februari stämmer utan avvikelse

  Scenario: En klumpsumma på banken matchas mot flera bokförda rader
    Givet en insättning på "3 000,00" på banken och bokförda inbetalningar på "1 000,00" och "2 000,00"
    När Emil parar ihop dem
    Så är alla tre raderna matchade

  Scenario: En grupp med olika summor nekas
    Givet en insättning på "3 000,00" på banken och en bokförd inbetalning på "2 900,00"
    När Emil parar ihop dem
    Så underkänns det och raderna är fortfarande omatchade

  Scenario: Ett kontoutdrag som inte går ihop ger inget resultat
    Givet ett kontoutdrag med ingående saldo "1 000,00", en rad på "-200,00" och utgående saldo "900,00"
    När det läses in
    Så underkänns det med felet "DOES_NOT_ADD_UP" och skillnaden "100,00"

  # BFL 5 kap. 4 §
  Scenario: Leverantörsreskontran stäms av mot skuldkontot
    Givet en leverantörsreskontra per "2027-01-31" med summan "12 500,00"
    Och att 2440 har "12 500,00" i kredit samma dag
    När januari stäms av
    Så stämmer leverantörsreskontran utan avvikelse

  # BFL 5 kap. 4 §
  Scenario: Kundreskontran skiljer sig från bokföringen
    Givet en kundreskontra per "2027-01-31" med summan "30 000,00"
    Och att 1510 har "28 750,00" i debet samma dag
    När januari stäms av
    Så är avvikelsen "1 250,00"

  Scenario: En reskontra per fel dag nekas
    Givet en kundreskontra per "2027-02-03"
    När den används för januari 2027
    Så underkänns den med felet "WRONG_DATE"

  # BFL 5 kap. 2 § tredje stycket
  Scenario: Med kontantmetoden stäms reskontran bara av vid årets slut
    Givet ett bolag med kontantmetoden och räkenskapsår som slutar "2027-12-31"
    När det räknas fram vad som ska stämmas av varje månad under 2027
    Så finns reskontrorna bara med i december
    Och bankkontot finns med varje månad

  Scenario: Ett sparkonto som stäms av en gång om året
    Givet ett sparkonto på 1940 som stäms av varje år och räkenskapsår som slutar "2027-12-31"
    När det räknas fram vad som ska stämmas av varje månad under 2027
    Så finns 1940 bara med i december

  Scenario: Saknad ingående balans blir ett fel och inte noll
    Givet att den ingående balansen för 1930 saknas
    När januari stäms av
    Så underkänns det med felet "OPENING_BALANCE_MISSING"
