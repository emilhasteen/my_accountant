# language: sv
# Utkast.
Egenskap: Skuggliggaren stämmer med Fortnox på öret

  Scenario: Ett importerat år stämmer
    Givet en SIE-export för ett helt räkenskapsår
    När den importeras och jämförs med Fortnox
    Så är balans- och resultaträkningen lika på öret

  Scenario: Avvikelse spärrar automatisk bokföring
    Givet en avvikelse på "0,01" för en tenant
    När nattens avstämning körs
    Så larmar systemet och spärrar automatisk bokföring för den tenanten
