# language: sv
Egenskap: Databasen är en kopia av Fortnox och håller bolagen isär

  Scenario: Bara hämtningen kan ändra kopian
    Givet verifikationen "A12" i kopian
    När appens roll försöker lägga till, ändra eller ta bort verifikationer i kopian
    Så nekar databasen

  Scenario: En köad verifikation är inte bokförd
    Givet en godkänd verifikation på "500,00"
    När den köas till Fortnox
    Så finns den i kön utan nummer
    Och är kopians saldon oförändrade

  Scenario: Numret kommer från Fortnox
    Givet en köad verifikation
    När Fortnox har tagit emot den som "A12" och den har hämtats
    Så går den att hitta på "A12" i sitt räkenskapsår
    Och är kön tom

  Scenario: Det som bokförts direkt i Fortnox kommer med
    Givet verifikationen "L5" utan motpart som bokförts i Fortnox
    När den hämtas
    Så går den att hitta på "L5" och ingår i saldona

  Scenario: Samma hämtning två gånger ändrar ingenting
    Givet verifikationerna "A12", "L5" och "D4" i kopian
    När samma verifikationer hämtas igen
    Så är kopian oförändrad

  Scenario: Fortnox gäller när kopian skiljer sig
    Givet verifikationen "A12" med texten "Porto" i kopian
    När den hämtas med texten "Frakt"
    Så har "A12" texten "Frakt"
    Och finns den tidigare versionen i historiken

  Scenario: Samma nummer i olika serier och år är olika verifikationer
    Givet "A12" från 2025, "A12" från 2026 och "D12" från 2026 i kopian
    När de söks på räkenskapsår och nummer
    Så hittas tre olika verifikationer

  Scenario: En verifikation i en låst period köas inte
    Givet att Fortnox är låst till och med "2026-01-31"
    När en verifikation med bokföringsdag "2026-01-15" ska köas
    Så avvisas den och kön är tom

  Scenario: Ett bolag ser aldrig ett annat bolags bokföring
    Givet verifikationen "A12" för tenant A
    När tenant B läser sin kopia
    Så är den tom

  Scenario: Utan bolag i sessionen syns inga rader
    Givet verifikationen "A12" för tenant A
    När verifikationerna läses utan att bolag är angivet
    Så syns inga rader
