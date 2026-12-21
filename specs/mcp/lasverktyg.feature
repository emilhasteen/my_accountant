# language: sv
# Utkast.
Egenskap: Frågor besvaras ur kärnan

  Scenario: Saldo på ett konto
    Givet en session för tenant A där 1930 har saldot "12 500,00"
    När verktyget för saldo anropas med kontot 1930
    Så svarar det "12 500,00"

  Scenario: Läsverktygen tar inget tenant-id
    Givet listan över MCP-verktyg
    När parametrarna granskas
    Så har inget verktyg en parameter för tenant
