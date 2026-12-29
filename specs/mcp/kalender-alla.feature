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

  Scenario: Rader från flera bolag klarmarkeras på en gång
    Givet en visad lista där rad 1 och 3 hör till tenant A och rad 2 till tenant B
    När raderna 1, 2 och 3 markeras som klara
    Så är de tre klara i sina egna bolags kalendrar
    Och svaret anger bolag, aktivitet och period för varje rad

  Scenario: En klarmarkering ångras från listan
    Givet att rad 2 i den visade listan har klarmarkerats för tenant B
    När rad 2 markeras som inte klar
    Så har aktiviteten i tenant B den status den hade före

  Scenario: En läsare kan inte klarmarkera
    Givet att Emil är ansvarig i tenant A men läsare i tenant B
    När en rad för tenant A och en för tenant B markeras som klara
    Så ändras ingen av dem och svaret säger att Emil bara kan läsa i tenant B

  Scenario: En godkänd avstämning hindrar att något ångras
    Givet att momsen i tenant A är klarmarkerad och avstämningen i tenant B är godkänd
    När båda raderna ångras i samma anrop
    Så nekas det med felet "RECONCILED" för tenant B och båda är fortfarande klara

  Scenario: En rad i ett bolag utan roll finns inte
    Givet koden för en aktivitet i tenant C, där Emil inte har någon roll
    När den markeras som klar
    Så säger svaret att koden inte finns, utan att nämna tenant C

  Scenario: Bara kalendern nås i de bolag som finns
    Givet en inloggning för alla bolag
    När verktygen listas
    Så finns "visa_alla_kalendrar" och "klarmarkera"
    Och inget verktyg läser eller ändrar något annat än kalendern i ett befintligt bolag

  Scenario: Alla bolag och ett bolags bokföring i samma chatt
    Givet instruktionerna från tenant A:s anslutning och från anslutningen för alla bolag
    När de läses
    Så säger de att båda kan vara på samtidigt
    Och att bokföring och ärenden bara gäller tenant A
