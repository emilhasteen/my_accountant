# language: sv
Egenskap: Godkända verifikationer lämnar appen som en SIE-fil

  Scenario: Filen innehåller det som är godkänt
    Givet två godkända verifikationer i kön
    När Emil exporterar en SIE-fil
    Så innehåller filen båda verifikationerna på öret
    Och är de inte bokförda i kopian

  # ADR 0020
  Scenario: Konteringen visas i chatten
    Givet två godkända verifikationer i kön
    När Emil exporterar en SIE-fil
    Så visar svaret konto, kontonamn, debet och kredit för varje rad i båda verifikationerna
    Och är raderna och summorna desamma som i filen

  # ADR 0018
  Scenario: Exporten anropar aldrig Fortnox
    Givet en godkänd verifikation i kön
    När Emil exporterar en SIE-fil
    Så har inget anrop gjorts till Fortnox

  Scenario: Samma verifikation exporteras inte två gånger av misstag
    Givet en verifikation som redan är exporterad
    När Emil exporterar nästa SIE-fil
    Så saknas verifikationen i den nya filen
    Och säger svaret att den väntar på att läsas in i Fortnox

  Scenario: Verifikationen får sitt nummer när den har lästs in
    Givet en exporterad verifikation
    När Emil har läst in filen i Fortnox som "A12" och hämtningen körs
    Så har verifikationen numret "A12" och kön är tom

  Scenario: En fil som lästs in två gånger upptäcks
    Givet en exporterad verifikation som finns som "A12" och "A13" i Fortnox
    När hämtningen körs
    Så får Emil veta att den är bokförd två gånger

  Scenario: Svenska tecken klarar resan
    Givet en godkänd verifikation med texten "Årsavgift för bredband på Öland"
    När filen läses med teckentabellen CP437
    Så är texten oförändrad

  Scenario: Fortnox sätter numret i serie A
    Givet en godkänd verifikation i kön
    När Emil exporterar en SIE-fil
    Så har verifikationen serien "A" och inget nummer i filen

  Scenario: Länken fungerar bara för den som är ansvarig i bolaget
    Givet en länk till en SIE-fil för tenant A
    När någon som bara har en roll i tenant B öppnar den
    Så nekas filen

  Scenario: Länken slutar gälla
    Givet en länk till en SIE-fil som skapades för 16 minuter sedan
    När Emil öppnar den
    Så nekas filen
    Och går samma export att få en ny länk till

  Scenario: En exporterad verifikation som inte syns i Fortnox väntar på besked
    Givet en exporterad verifikation som saknas i Fortnox
    När hämtningen har körts
    Så visas den som väntande med dagen den exporterades

  Scenario: Emil återkallar en exporterad verifikation
    Givet en exporterad verifikation som saknas i Fortnox
    När Emil säger att den ska bort
    Så visas den inte längre som väntande
    Och finns det kvar vem som återkallade den och när

  Scenario: En period som har låsts efter godkännandet stoppar verifikationen
    Givet en godkänd verifikation med bokföringsdag "2026-01-15"
    Och att Fortnox sedan har låsts till och med "2026-01-31"
    När Emil exporterar en SIE-fil
    Så saknas verifikationen i filen
    Och säger svaret att perioden är låst

  # Prov i ett testbolag: hakparenteser i texten kom ut som vanliga parenteser.
  Scenario: Hakparenteser blir vanliga parenteser
    Givet en godkänd verifikation med texten "Porto [januari]"
    När Emil exporterar en SIE-fil
    Så börjar texten i filen med "Porto (januari)"
    Och finns inga hakparenteser i filen

  Scenario: En lång text kortas men referensen är hel
    Givet en godkänd verifikation med en text på 300 tecken
    När Emil exporterar en SIE-fil
    Så är texten i filen högst 100 tecken
    Och slutar den med hela referensen

  Scenario: Svaret visar hur gamla uppgifterna från Fortnox är
    Givet en kopia som hämtades "2026-12-20"
    När Emil exporterar en SIE-fil "2026-12-29"
    Så säger svaret att låsta perioder är kända till och med hämtningen "2026-12-20"
