# language: sv
# ADR 0020
Egenskap: Konteringen visas som en tabell

  Scenario: Varje rad visas med konto, namn och belopp
    Givet en verifikation med 500,00 kr i debet på 6250 "Porto" och i kredit på 1930 "Bank"
    När tabellen tas fram
    Så har den raden 6250 "Porto" med 500,00 kr i debet
    Och har den raden 1930 "Bank" med 500,00 kr i kredit
    Och är summan 500,00 kr i debet och 500,00 kr i kredit

  Scenario: Ett konto utan känt namn gissas inte
    Givet en verifikation med en rad på 6250, som saknar namn
    När tabellen tas fram
    Så är namnet tomt för 6250
