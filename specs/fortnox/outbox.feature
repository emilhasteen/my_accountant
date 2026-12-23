# language: sv
# Utkast.
Egenskap: Outboxen bokför exakt en gång

  Scenario: Krasch efter anrop ger ingen dubblett
    Givet en outbox-rad för verifikationen "V1"
    När workern kraschar efter anropet till Fortnox men före kvittensen
    Och workern startar om
    Så finns "V1" exakt en gång i Fortnox

  Scenario: En verifikation utan sitt underlag är inte klar
    Givet en outbox-rad för verifikationen "V1" med ett underlag
    När Fortnox tar emot verifikationen men inte filen
    Så visas "V1" som ofullständig
    Och försöker workern bifoga filen igen utan att bokföra på nytt
