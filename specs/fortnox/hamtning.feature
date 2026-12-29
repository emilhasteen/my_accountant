# language: sv
Egenskap: Kopian innehåller det som är bokfört i Fortnox

  Scenario: Bokföring som gjorts direkt i Fortnox hämtas
    Givet verifikationen "L5" som bokförts direkt i Fortnox
    När Emil ber om en hämtning
    Så finns "L5" i kopian

  Scenario: Alla räkenskapsår hämtas
    Givet räkenskapsåren 2024, 2025 och 2026 i Fortnox
    När Emil ber om en hämtning
    Så finns alla tre åren i kopian med sina verifikationer

  Scenario: Inget hämtas av sig självt
    Givet en kopia som hämtades för tre dagar sedan
    När Emil frågar om ett saldo
    Så görs inget anrop till Fortnox
    Och visar svaret när kopian hämtades

  Scenario: En hämtning gäller bara ett bolag
    Givet tenant A och tenant B som båda är kopplade till Fortnox
    När Emil ber om en hämtning i tenant A
    Så hämtas bara tenant A

  Scenario: En avbruten hämtning lämnar kopian orörd
    Givet en kopia från i går
    När hämtningen avbryts halvvägs
    Så är kopian från i går oförändrad

  Scenario: En fil som inte går ihop sparas inte
    Givet en SIE-fil där konto 1930 skiljer 0,01 från sin utgående balans
    När Emil ber om en hämtning
    Så blir felet "DOES_NOT_ADD_UP" med konto 1930 och 0,01
    Och är kopian oförändrad

  Scenario: En verifikation har försvunnit i Fortnox
    Givet "A12" i kopian som inte längre finns i Fortnox
    När Emil ber om en hämtning
    Så säger svaret att "A12" har försvunnit
    Och finns "A12" kvar i historiken men inte i saldona

  Scenario: Strukna rader räknas inte
    Givet en verifikation med en struken rad och en tillagd rad
    När den hämtas
    Så har den bara de rader som gäller

  Scenario: Ingående balanser följer med
    Givet att konto 1930 har ingående balans 1000,00 för 2026
    När Emil ber om en hämtning
    Så är den ingående balansen för 1930 1000,00

  Scenario: Ingående balanser som saknas blir inte noll
    Givet en SIE-fil för 2027 utan ingående balanser
    När Emil har hämtat och någon frågar efter ingående balans för 1930
    Så blir svaret att den saknas, inte noll

  Scenario: Svenska tecken är hela
    Givet en verifikation med texten "Årsavgift för bredband på Öland"
    När den hämtas
    Så är texten oförändrad

  Scenario: Bara en hämtning åt gången
    Givet en hämtning som pågår för bolaget
    När Emil ber om en till
    Så blir felet "FETCH_RUNNING"

  Scenario: Ett bolag som inte är kopplat
    Givet ett bolag utan koppling till Fortnox
    När Emil ber om en hämtning
    Så blir felet "NOT_CONNECTED"

  Scenario: En läsare kan inte hämta
    Givet en användare med rollen läsare
    När användaren ber om en hämtning
    Så blir felet "READ_ONLY"
