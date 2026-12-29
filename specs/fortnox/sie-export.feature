# language: sv
# Utkast.
Egenskap: Godkända verifikationer lämnar appen som en SIE-fil

  Scenario: Filen innehåller det som är godkänt
    Givet två godkända verifikationer i kön
    När Emil exporterar en SIE-fil
    Så innehåller filen båda verifikationerna på öret
    Och är de inte bokförda i kopian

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
