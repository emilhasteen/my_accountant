# language: sv
# Utkast. Kompletteras när de öppna frågorna är besvarade.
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

  Scenario: Kalenderverktygen tar inget tenant-id
    Givet listan över MCP-verktyg
    När parametrarna granskas
    Så har inget verktyg en parameter för tenant
