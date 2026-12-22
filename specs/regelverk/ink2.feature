# language: sv
# Utkast.
Egenskap: INK2 finns komplett i kompetensarkivet

  Scenario: Alla punkter på räkenskapsschemat finns
    När fälten i delen "INK2R" för perioden "2025P4" läses
    Så finns punkterna 2.1 till 2.50 och 3.1 till 3.27

  Scenario: Alla skattemässiga justeringar finns
    När fälten i delen "INK2S" för perioden "2025P4" läses
    Så finns punkterna 4.1 till 4.22 med sina underpunkter
    Och upplysningarna om uppdragstagare och revision finns

  Scenario: Varje konto hör till ett fält
    När kontoplanens konton jämförs med fälten på "INK2R"
    Så hör varje konto till exakt ett fält eller till ett motiverat undantag

  # SKV 294, punkt 4.20
  Scenario: Lån från aktieägare pekar på rätt konton
    När "ink2 4.20" läses
    Så pekar fältet på kontona 2393 och 2893

  # SKV 294, punkt 4.9
  Scenario: En justering kan ha både plus och minus
    När "ink2 4.9" läses
    Så har fältet en plusruta och en minusruta
