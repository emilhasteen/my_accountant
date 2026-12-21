# language: sv
# Varje scenario citerar sin källa. Spårbarhet: lag -> scenario -> kod.
Egenskap: Bokföringslagens regler finns som läsbar och spårbar kontext

  Scenario: Varje regel har en källa och ett scenario
    Givet regelfilen "regelverk/bokforingslagen.md"
    När reglerna läses
    Så har varje regel en rad "Källa:" med lag och paragraf
    Och citerar minst ett scenario i den här filen samma källa

  # BFL 5 kap. 2 §, BFNAR 2013:2 p. 3.1–3.3
  Scenario: Kontanta betalningar ska bokföras senast påföljande arbetsdag
    Givet regeln om när kontanta in- och utbetalningar ska bokföras
    Så anger den "påföljande arbetsdag" och källan "BFL 5 kap. 2 §"

  # BFNAR 2013:2 p. 3.6–3.8
  Scenario: Senareläggning är regelparametrar, inte text i koden
    Givet regeln om senareläggning av bokföringen
    Så finns parametrarna 50 dagar efter månad, 50 dagar efter kvartal och 60 dagar efter år
    Och anger var och en sitt villkor och källan "BFNAR 2013:2"

  # BFL 5 kap. 5 §
  Scenario: Rättelse sker med en ny verifikation
    Givet regeln om rättelse av bokföringsposter
    Så anger den att det ursprungliga ska framgå och källan "BFL 5 kap. 5 §"

  # BFL 5 kap. 2 § tredje stycket
  Scenario: Kontantmetodens gräns är en parameter
    Givet regeln om när kontantmetoden får användas
    Så finns parametern nettoomsättning normalt högst 3 000 000 kr
    Och anger den att obetalda fordringar och skulder bokförs vid räkenskapsårets slut

  # BFL 7 kap. 2 §
  Scenario: Arkiveringstiden anges med källa
    Givet regeln om arkivering
    Så anger den "till och med sjunde året efter utgången av det kalenderår då räkenskapsåret avslutades"
