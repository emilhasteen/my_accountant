# language: sv
Egenskap: Ett nytt bolag skapas via Claude

  Bakgrund:
    Givet att Emil får skapa bolag

  Scenario: Ett nytt bolag går att ansluta till direkt
    När Emil skapar bolaget "Exempel AB"
    Så är Emil ansvarig i "Exempel AB"
    Och bolagets adress finns hos inloggningstjänsten
    Och svaret visar adressen och hur den läggs till i Claude

  Scenario: Onboardingen tar vid i det nya bolaget
    Givet att Emil har skapat bolaget "Exempel AB"
    När bolagets uppgifter visas i dess egen anslutning
    Så finns en fråga för varje obligatorisk uppgift

  Scenario: Samma anrop två gånger ger ett bolag
    När samma anrop om att skapa "Exempel AB" skickas två gånger
    Så finns ett enda bolag och båda svaren visar samma adress

  Scenario: Den som inte är utpekad får inte skapa bolag
    Givet en användare som är ansvarig i tenant A men inte får skapa bolag
    När användaren skapar bolaget "Exempel AB"
    Så nekas det med felet "NOT_ALLOWED" och inget skapas

  Scenario: Ett namn som redan finns skapar inget
    Givet att Emil har en roll i bolaget "Exempel AB"
    När Emil skapar bolaget "exempel ab"
    Så skapas inget och svaret säger att bolaget redan finns

  Scenario: Inloggningstjänsten svarar inte
    Givet att inloggningstjänsten ligger nere
    När Emil skapar bolaget "Exempel AB"
    Så finns inget nytt bolag och svaret säger vad som gick fel
    Och samma anrop lyckas när tjänsten svarar igen

  Scenario: Gränsen hos inloggningstjänsten är nådd
    Givet att inloggningstjänsten inte tar emot fler adresser
    När Emil skapar bolaget "Exempel AB"
    Så finns inget nytt bolag och svaret säger att gränsen är nådd

  Scenario: Nyckeln till inloggningstjänsten saknas
    Givet en server utan nyckel till inloggningstjänsten
    När Emil skapar bolaget "Exempel AB"
    Så skapas inget och svaret säger vilken inställning som saknas
    Och kalendern för alla bolag fungerar som vanligt

  Scenario: Ett befintligt bolag påverkas aldrig
    Givet tenant C, där Emil inte har någon roll
    När Emil skapar bolaget "Exempel AB"
    Så är tenant C:s roller oförändrade
