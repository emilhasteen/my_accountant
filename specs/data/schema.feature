# language: sv
# Utkast.
Egenskap: Databasen skyddar journalen och tenants

  Scenario: Applikationen kan inte ändra en verifikation
    Givet en bokförd verifikation i databasen
    När applikationsrollen försöker köra UPDATE eller DELETE på den
    Så nekar databasen

  Scenario: Verifikation och outbox skrivs i samma transaktion
    Givet en godkänd verifikation
    När den sparas
    Så finns både verifikationen och en outbox-rad, eller ingen av dem
