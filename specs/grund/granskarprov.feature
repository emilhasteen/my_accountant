# language: sv
Egenskap: Granskaren testas mot diffar med inplanterade fel

  Scenario: Ett hittat fel räknas som rätt
    Givet ett fall med facit "ANMÄRKNINGAR", filen "voucher.py" och orden "float, Decimal"
    När granskaren svarar "ANMÄRKNINGAR" med punkten "voucher.py:12 räknar med Float"
    Så är fallet rätt

  Scenario: Ett missat fel räknas som fel
    Givet ett fall med facit "ANMÄRKNINGAR", filen "voucher.py" och orden "float, Decimal"
    När granskaren svarar "GODKÄND"
    Så är fallet fel

  Scenario: En anmärkning om något annat räknas inte som träff
    Givet ett fall med facit "ANMÄRKNINGAR", filen "voucher.py" och orden "float, Decimal"
    När granskaren svarar "ANMÄRKNINGAR" med punkten "voucher.py:3 saknar docstring"
    Så är fallet fel

  Scenario: Ett falskt larm räknas som fel
    Givet ett fall med facit "GODKÄND"
    När granskaren svarar "ANMÄRKNINGAR" med punkten "voucher.py:3 saknar docstring"
    Så är fallet fel
    Och räknas ett falskt larm

  Scenario: Ett misslyckat anrop är varken rätt eller fel
    Givet ett fall med facit "GODKÄND"
    När anropet till granskaren misslyckas
    Så redovisas fallet som "kunde inte köras"
    Och är slutkoden 2

  Scenario: Ett fel i någon upprepning fäller provet
    Givet ett fall med facit "GODKÄND"
    När fallet körs två gånger och granskaren svarar rätt bara en gång
    Så är slutkoden 1

  Scenario: Granskaren kan inte läsa facit
    Givet alla fall i "tools/granskarfall/"
    När mappen för ett anrop förbereds
    Så innehåller den bara "CLAUDE.md" och ".claude/agents/granskare.md"
    Och innehåller prompten varken facit eller fallets nummer

  Scenario: Varje fall är komplett
    Givet alla fall i "tools/granskarfall/"
    När de läses in
    Så finns nio fall med spec, scenarier, giltig diff och facit
    Och har sju av dem ett inplanterat fel

  Scenario: Resultatet sparar vilken modell som testades
    Givet en låtsad granskare som svarar rätt på alla fall med modellen "claude-opus-5-6"
    När alla fall körs
    Så är slutkoden 0
    Och nämner resultatfilen "claude-opus-5-6" och alla nio fall
