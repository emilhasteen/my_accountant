# language: sv
Egenskap: Appen körs på en server i Sverige som Claude når

  Scenario: Bara webbservern nås utifrån
    Givet att alla containrar är igång
    När portarna som nås utifrån listas
    Så är det bara webbserverns

  Scenario: Appen kan inte gå förbi bolagens gränser
    Givet att alla containrar är igång
    När appens databasanvändare granskas
    Så har den bara rollen "app"

  Scenario: Ett nytt bolag går att ansluta till
    Givet ett bolag som har lagts till med kommandot
    Och en användare som har fått rollen "ansvarig"
    När Claude ansluter till adressen som skrevs ut
    Så visar verktyget "vilket_bolag" bolagets namn

  Scenario: En kopia går att återställa
    Givet ett ärende med en anteckning
    Och en krypterad kopia av databasen
    När kopian återställs till en tom databas
    Så finns ärendet kvar med anteckningen

  Scenario: En återställning skriver aldrig över en databas som används
    Givet en databas med ett ärende
    När en kopia återställs till den
    Så avbryts återställningen
    Och är ärendet oförändrat

  Scenario: Databasen går att flytta till en annan leverantör
    Givet en tom Postgres där ägaren inte är superuser
    När migreringarna körs och en kopia återställs dit
    Så finns ärendena kvar
    Och bolagen är fortfarande skilda från varandra

  Scenario: En misslyckad migrering stoppar uppdateringen
    Givet att en version av appen är igång
    När en ny version har en migrering som misslyckas
    Så svarar den gamla versionen fortfarande

  Scenario: Hemligheter hamnar inte i loggen
    Givet att alla containrar är igång
    När ett anrop misslyckas
    Så innehåller loggen varken lösenord eller token
