# language: sv
Egenskap: Kalendern visas per bolag

  Scenario: Det försenade visas först
    Givet en session för tenant A där momsen för "2027-Q1" inte är markerad som klar
    När kalendern visas den "2027-05-20"
    Så står momsen för "2027-Q1" först med status "försenad"

  Scenario: En avbockad aktivitet är klar
    Givet en session för tenant A
    När momsen för "2027-Q1" markeras som klar
    Så visar kalendern den med status "klar" och vem som markerade den

  Scenario: Avbockningar delas aldrig mellan bolag
    Givet att tenant A har markerat momsen för "2027-Q1" som klar
    När tenant B visar sin kalender den "2027-05-10"
    Så har momsen för "2027-Q1" status "kommande"

  Scenario: En avbockning kan ångras
    Givet att tenant A har markerat momsen för "2027-Q1" som klar
    När markeringen tas bort den "2027-05-10"
    Så har momsen för "2027-Q1" status "kommande"

  Scenario: En egen aktivitet syns bara för sitt bolag
    Givet att tenant A har lagt till "Skicka underlag till revisorn" varje månad
    När tenant A och tenant B visar sina kalendrar
    Så finns aktiviteten bara hos tenant A

  Scenario: En lagstyrd aktivitet kan inte avslutas
    Givet en session för tenant A med kvartalsmoms
    När aktiviteten "moms" avslutas
    Så underkänns det och momsen finns kvar i kalendern

  Scenario: En saknad momsperiod ger en fråga, inte ett datum
    Givet en session för ett momsregistrerat bolag utan angiven momsperiod
    När kalendern visas
    Så anger svaret att momsperioden saknas och hänvisar till onboardingen

  Scenario: Kalenderverktygen tar inget tenant-id
    Givet listan över MCP-verktyg
    När parametrarna granskas
    Så har inget verktyg en parameter för tenant
