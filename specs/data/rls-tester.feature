# language: sv
# Utkast.
Egenskap: Tenants ser aldrig varandras data

  Scenario: Tenant A ser inget från tenant B
    Givet data för tenant A och tenant B i alla tabeller
    När en session för tenant A läser varje tabell
    Så får den noll rader som tillhör tenant B

  Scenario: En ny tabell utan RLS fäller grinden
    Givet en tabell utan RLS-policy
    När RLS-testerna körs
    Så misslyckas de och namnger tabellen
