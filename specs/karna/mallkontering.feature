# language: sv
Egenskap: En mall fördelar ett underlag på flera konton

  # Mervärdesskattelagen (2023:200) 13 kap. 6 och 29 §§
  Scenario: Elräkning delas mellan verksamheten och eget uttag
    Givet en enskild firma och en elräkning på "1 250,00" varav moms "250,00"
    Och en mall med 60 % på 5020 med avdragsgill moms och resten som eget uttag på 2013
    När kärnan konterar elräkningen mot 2440
    Så blir raderna
      | konto | debet  | kredit   |
      | 5020  | 600,00 |          |
      | 2641  | 150,00 |          |
      | 2013  | 500,00 |          |
      | 2440  |        | 1 250,00 |

  # Mervärdesskattelagen (2023:200) 13 kap. 6 och 29 §§
  Scenario: Andelen gäller kostnad, moms och öresavrundning, och resten är eget uttag
    Givet en enskild firma och en elräkning med kostnaden "1 000,20", momsen "250,05", öresavrundningen "-0,25" och "1 250,00" att betala
    Och en mall med 33 % på 5020 med avdragsgill moms och resten som eget uttag på 2013
    När kärnan konterar elräkningen mot 2440
    Så blir raderna
      | konto | debet  | kredit   |
      | 5020  | 330,07 |          |
      | 2641  | 82,52  |          |
      | 3740  |        | 0,08     |
      | 2013  | 837,49 |          |
      | 2440  |        | 1 250,00 |

  # Mervärdesskattelagen (2023:200) 13 kap. 26 §
  Scenario: El till stadigvarande bostad ger inget momsavdrag
    Givet en enskild firma och en elräkning på "1 250,00" varav moms "250,00"
    Och en mall med 60 % på 5020 utan avdragsgill moms och resten som eget uttag på 2013
    När kärnan konterar elräkningen mot 2440
    Så blir raderna
      | konto | debet  | kredit   |
      | 5020  | 750,00 |          |
      | 2013  | 500,00 |          |
      | 2440  |        | 1 250,00 |

  Scenario: Öret som blir över försvinner inte
    Givet ett underlag på "100,01" utan moms
    Och en mall med 50 % på 5020 och 50 % på 6110
    När kärnan konterar underlaget
    Så får 5020 "50,01" och 6110 "50,00"

  Scenario: Andelar som inte blir 100 % underkänns
    Givet en mall med 60 % på 5020 och 30 % på 6110
    När kärnan konterar ett underlag
    Så underkänns mallen med felet "SHARES_NOT_100"

  Scenario: Fast belopp och resten
    Givet en enskild firma och ett underlag på "1 250,00" varav moms "250,00"
    Och en mall med "500,00" på 5020 med avdragsgill moms och resten som eget uttag på 2013
    När kärnan konterar underlaget mot 2440
    Så får 5020 "400,00", 2641 "100,00" och 2013 "750,00"

  Scenario: Ett fast belopp som är större än underlaget underkänns
    Givet ett underlag på "400,00"
    Och en mall med "500,00" på 5020 och resten som eget uttag på 2013
    När kärnan konterar underlaget
    Så underkänns mallen med felet "EXCEEDS_TOTAL"

  Scenario: Eget uttag underkänns i ett aktiebolag
    Givet ett aktiebolag och en mall med en rad för eget uttag
    När kärnan konterar ett underlag
    Så underkänns mallen med felet "OWNER_WITHDRAWAL_IN_AB"
