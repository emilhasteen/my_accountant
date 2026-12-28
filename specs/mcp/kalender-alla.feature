# language: sv
Egenskap: Frister för alla bolag visas i en lista

  Scenario: Listan blandar bolagen i datumordning med det försenade först
    Givet att Emil har en roll i tenant A och tenant B
    Och att momsen för "2027-Q1" är försenad i tenant B
    När alla kalendrar visas den "2027-05-20"
    Så står tenant B:s moms för "2027-Q1" först
    Och varje rad anger bolagets namn

  Scenario: Ett bolag utan roll syns inte
    Givet att Emil har en roll i tenant A men inte i tenant C
    När alla kalendrar visas
    Så finns varken tenant C:s namn eller dess frister i svaret

  Scenario: En borttagen roll gäller direkt
    Givet att Emils roll i tenant B har tagits bort
    När alla kalendrar visas med samma inloggning som tidigare
    Så finns tenant B inte i svaret

  Scenario: Ett bolag som saknar uppgifter redovisas
    Givet att tenant B saknar momsperiod
    När alla kalendrar visas
    Så visas tenant A:s frister
    Och tenant B står under "utan_kalender" med uppgiften som saknas

  Scenario: Egna aktiviteter och egna dagar finns med
    Givet att tenant A har den egna aktiviteten "Skicka underlag till revisorn"
    Och att tenant B har en egen dag för momsen "2027-Q1"
    När alla kalendrar visas
    Så finns båda i listan, momsen på den egna dagen med lagens dag bredvid

  Scenario: Anslutningen för alla bolag når inget annat än kalendern
    Givet en inloggning för alla bolag
    När den används på tenant A:s adress
    Så nekas anropet

  Scenario: Ett bolags anslutning når inte listan
    Givet en inloggning för tenant A
    När den används på adressen för alla bolag
    Så nekas anropet
