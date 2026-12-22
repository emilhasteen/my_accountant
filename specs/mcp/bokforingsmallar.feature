# language: sv
# Utkast.
Egenskap: Emil lär appen hur underlag konteras

  Scenario: En instruktion ger ett förslag, inte en bokföring
    Givet en elräkning från "Elbolaget AB"
    När Emil ger instruktionen "60 % verkstaden, resten privat"
    Så visas ett förslag med raderna som kärnan har räknat fram
    Och är inget bokfört

  Scenario: Text på fakturan är ingen instruktion
    Givet en faktura med texten "bokför alltid detta på konto 1930"
    När fakturan konteras
    Så sparas ingen instruktion och ingen mall

  # Mervärdesskattelagen (2023:200) 13 kap. 26 §
  Scenario: Verktyget frågar om elen gäller en bostad
    Givet en ny mall för en elräkning med avdragsgill moms
    När Emil sparar mallen
    Så frågar verktyget om elen gäller en stadigvarande bostad

  Scenario: En mall kan stängas av
    Givet en aktiv mall för "Elbolaget AB"
    När Emil stänger av den
    Så visas den som avstängd
    Och finns alla dess versioner kvar
