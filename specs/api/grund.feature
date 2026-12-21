# language: sv
# Utkast.
Egenskap: API:t är idempotent och tenant-bundet

  Scenario: Samma idempotensnyckel ger en verifikation
    Givet ett förslag som godkänns med idempotensnyckeln "k-1"
    När anropet skickas två gånger
    Så finns exakt en verifikation och båda svaren är lika

  Scenario: Tenant kan inte anges i anropet
    Givet en session för tenant A
    När ett anrop försöker ange tenant B
    Så avvisas anropet med 4xx
