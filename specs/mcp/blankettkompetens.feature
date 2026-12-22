# language: sv
Egenskap: Emil och Claude resonerar fram hur ett fält fylls i, sedan sparas det

  Scenario: Ett förslag visas innan det sparas
    När Claude föreslår en definition av "ink2 4.6a"
    Så innehåller svaret regeln i klartext, källan och ett räkneexempel uträknat av kärnan
    Och definitionen används inte förrän Emil har sagt ja

  Scenario: Det som sparas är det som visades
    Givet ett förslag för "ink2 4.6a" som Emil har sett
    När Emil säger ja och förslaget sparas
    Så är den sparade definitionen identisk med förslaget

  Scenario: Ett förslag som inte håller kan inte sparas
    Givet ett förslag för "ink2 4.6a" där räkneexemplet inte stämmer
    När förslaget sparas
    Så avvisas det med "EXAMPLE_MISMATCH"

  Scenario: En ändring visas som en skillnad
    Givet version 1 av "ink2 4.3c"
    När Claude föreslår en ny definition av "ink2 4.3c"
    Så visar svaret vad som ändras mot version 1

  Scenario: Luckorna i en blankett syns
    Givet blanketten "INK2" med 3 fält i index och 1 fält definierat
    När Emil frågar vad som återstår för "INK2"
    Så listas de 2 fält som saknar definition

  Scenario: Uppgifter om ett bolag hamnar inte i arkivet
    Givet en session för bolaget "Testbolaget AB"
    När Claude föreslår en definition vars resonemang nämner "Testbolaget AB"
    Så avvisas förslaget med "CONTAINS_COMPANY_DATA"

  Scenario: En ny blankett kräver ingen ny kod
    Givet att blanketten "NE" inte finns i arkivet
    När blanketten "NE" och fältet "ne r1" har föreslagits och sparats
    Så visas "ne r1" med regel och källa
