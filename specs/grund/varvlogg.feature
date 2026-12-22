# language: sv
Egenskap: Orsaken till varje underkänt varv sparas och följer med i PR:en

  Scenario: En röd grind sparar vilka steg som föll
    Givet ett byggvarv för noden "karna/pengar" i fas "implementation"
    När grinden är röd i steget "pyright" med felet "money.py:12: fel typ"
    Så har varv 1 källan "grind" och en orsak med "pyright" och "money.py:12: fel typ"

  Scenario: En grön grind sparar ingenting
    Givet ett byggvarv för noden "karna/pengar" i fas "implementation"
    När grinden är grön
    Så är varvloggen för "karna/pengar" tom

  Scenario: En underkänd granskning sparar anmärkningen
    Givet ett byggvarv för noden "karna/pengar" i fas "granskning"
    När ett varv räknas med orsaken "money.py:30 använder float"
    Så har varv 1 källan "granskning" och en orsak med "money.py:30 använder float"

  Scenario: Ett varv utan orsak räknas inte
    Givet ett byggvarv för noden "karna/pengar" i fas "granskning"
    När ett varv räknas utan orsak
    Så avvisas kommandot och felet nämner "--orsak"
    Och är antalet varv 0

  Scenario: Orsakerna skrivs ut när noden är byggd
    Givet att noden "karna/pengar" har två underkända varv i loggen
    När fasen sätts till "byggd"
    Så skrivs rubriken "## Underkända varv" med två punkter

  Scenario: En nod utan underkända varv ger inget avsnitt
    Givet att noden "karna/pengar" saknar underkända varv
    När fasen sätts till "byggd"
    Så skrivs ingen rubrik "## Underkända varv"

  Scenario: En lång orsak kortas
    Givet ett byggvarv för noden "karna/pengar" i fas "granskning"
    När ett varv räknas med en orsak på 1000 tecken
    Så är den sparade orsaken högst 300 tecken

  Scenario: Ett avbrutet försök syns i nästa
    Givet att noden "karna/pengar" har två underkända varv i loggen
    När noden släpps och reserveras igen
    Så finns de två varven kvar i loggen
    Och är antalet varv 0

  Scenario: En äldre databas får tabellen
    Givet en körningsdatabas utan tabellen "varvlogg"
    När databasen öppnas
    Så finns tabellen "varvlogg" och de gamla raderna är kvar
