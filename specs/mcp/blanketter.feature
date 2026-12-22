# language: sv
Egenskap: Emil frågar om fält och fyller i blanketter via Claude

  Bakgrund:
    Givet en session för ett aktiebolag med avslutat räkenskapsår

  Scenario: Fråga om ett fält
    När Emil frågar om "INK2 4.6 a"
    Så innehåller svaret anvisningen, källan och bolagets belopp
    Och beloppets spår visas

  Scenario: Det som saknar svar visas först
    Givet att "ink2 4.3c" saknar svar
    När Emil ber om blanketten "INK2"
    Så står "ink2 4.3c" först i svaret med frågan som avgör det

  Scenario: En bedömning sparas med motivering
    När Emil svarar 1200 kr på "ink2 4.3c" med motiveringen "böter"
    Så används beloppet i blanketten
    Och svaret sparas med tidpunkt och vem

  Scenario: Ett uträknat fält kan inte skrivas över
    När Emil svarar 5000 kr på "ink2 3.1"
    Så avvisas svaret
    Och svaret säger att beloppet kommer från bokföringen

  Scenario: Det Emil inte kan svara på blir ett ärende
    Givet att "ink2 4.3c" saknar svar
    När Emil säger att svaret får vänta
    Så skapas ett ärende med taggen "ink2 4.3c" och räkenskapsåret

  Scenario: Kompetens som saknas går att bygga upp på en gång
    Givet att "ink2 4.8a" inte är definierat i arkivet
    När Emil frågar om "ink2 4.8a"
    Så säger svaret att definitionen saknas
    Och inget belopp visas

  Scenario: Öppna ärenden om fältet visas
    Givet ett öppet ärende med taggen "ink2 4.3c"
    När Emil frågar om "ink2 4.3c"
    Så visas ärendets nummer och titel

  # SFL 32 kap. 2 §
  Scenario: Blanketten visar samma sista dag som kalendern
    Givet att räkenskapsåret gick ut "2026-06-30"
    När Emil ber om blanketten "INK2"
    Så är sista dagen densamma som i kalendern

  Scenario: En ifylld blankett bockar inte av kalendern
    När Emil ber om blanketten "INK2"
    Så är aktiviteten för inkomstdeklarationen inte avbockad
