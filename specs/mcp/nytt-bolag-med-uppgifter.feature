# language: sv
Egenskap: Ett bolag skapas med alla uppgifter i ett steg

  Bakgrund:
    Givet att Emil får skapa bolag

  Scenario: Från första meddelandet till kalendern i samma chatt
    Givet alla obligatoriska uppgifter för den enskilda firman "Exempel Bygg"
    När Emil skapar bolaget med uppgifterna
    Så visar "Alla bolag" fristerna för "Exempel Bygg"
    Och svaret visar de närmaste fristerna och vad som är kvar att göra

  Scenario: Alla frågor kommer på en gång
    När "Exempel AB" provas med bara bolagsformen "aktiebolag"
    Så finns en fråga för varje obligatorisk uppgift som saknas
    Och inget bolag är skapat

  # BFL 3 kap. 1 §
  Scenario: En enskild firma får ingen fråga om räkenskapsåret
    När "Exempel Bygg" provas med bolagsformen "enskild firma"
    Så är räkenskapsårets sista månad 12, med skälet "BFL 3 kap. 1 §"

  Scenario: En låg omsättning besvarar frågan om 40 miljoner
    När "Exempel AB" provas med nettoomsättningen "900 000,00"
    Så är svaret om momsunderlag över 40 miljoner nej, med skälet angivet

  Scenario: En hög omsättning ger en fråga
    När "Exempel AB" provas med nettoomsättningen "35 000 000,00"
    Så finns frågan om momsunderlag över 40 miljoner kvar

  Scenario: Inget skapas med halva uppgifter
    När bolaget "Exempel AB" skapas utan momsperiod men med övriga uppgifter
    Så skapas inget och svaret säger att momsperioden saknas

  Scenario: En enskild firmas nummer efterfrågas aldrig
    När "Exempel Bygg" provas med bolagsformen "enskild firma"
    Så finns ingen fråga om organisationsnummer
    Och svaret säger att numret läggs in på servern

  Scenario: Samma anrop två gånger ger ett bolag med en version av uppgifterna
    När samma anrop om att skapa bolaget med uppgifter skickas två gånger
    Så finns ett enda bolag och dess uppgifter har version 1

  Scenario: Ett befintligt bolags uppgifter går inte att nå
    Givet tenant A med uppgifter, där Emil är ansvarig
    När Emil skapar ett bolag med samma namn och andra uppgifter
    Så skapas inget och tenant A:s uppgifter är oförändrade
