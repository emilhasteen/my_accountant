# language: sv
Egenskap: Företagsprofilen har en fast mall

  Scenario: Varje fält säger vad det är och vad det styr
    Givet mallen i "regelverk/foretagsprofil.md"
    När fälten läses
    Så har varje fält kod, typ, vem det gäller, om det är obligatoriskt och en fråga
    Och finns varje regel som ett fält pekar på i regelverket

  Scenario: Allt som kalendern behöver finns i mallen
    Givet mallen i "regelverk/foretagsprofil.md"
    Så är bolagsform, räkenskapsårets sista månad, momsperiod, arbetsgivare, preliminärskatt, handel inom EU och momsunderlag över 40 mnkr obligatoriska för AB och EF

  Scenario: Uppgifter som ändras gäller från ett datum
    Givet mallen i "regelverk/foretagsprofil.md"
    Så ändras momsperiod, bokföringsmetod och senareläggning över tiden
    Men ändras inte bolagsform

  Scenario: Mallen innehåller inga uppgifter om ett bolag
    Givet mallen i "regelverk/foretagsprofil.md"
    Så finns inget organisationsnummer eller personnummer i den
