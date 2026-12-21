# language: sv
# Utkast.
Egenskap: Outboxen bokför exakt en gång

  Scenario: Krasch efter anrop ger ingen dubblett
    Givet en outbox-rad för verifikationen "V1"
    När workern kraschar efter anropet till Fortnox men före kvittensen
    Och workern startar om
    Så finns "V1" exakt en gång i Fortnox
