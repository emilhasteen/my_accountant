# language: sv
Egenskap: Kalendern visas per bolag

  Scenario: Det försenade visas först
    Givet en session för tenant A där momsen för "2027-Q1" inte är markerad som klar
    När kalendern visas den "2027-05-20"
    Så står momsen för "2027-Q1" först med status "försenad"

  Scenario: En avbockad aktivitet är klar
    Givet en session för tenant A
    När momsen för "2027-Q1" markeras som klar
    Så visar kalendern den med status "klar" och vem som markerade den

  Scenario: Avbockningar delas aldrig mellan bolag
    Givet att tenant A har markerat momsen för "2027-Q1" som klar
    När tenant B visar sin kalender den "2027-05-10"
    Så har momsen för "2027-Q1" status "kommande"

  Scenario: En avbockning kan ångras
    Givet att tenant A har markerat momsen för "2027-Q1" som klar
    När markeringen tas bort den "2027-05-10"
    Så har momsen för "2027-Q1" status "kommande"

  Scenario: En egen aktivitet syns bara för sitt bolag
    Givet att tenant A har lagt till "Skicka underlag till revisorn" varje månad
    När tenant A och tenant B visar sina kalendrar
    Så finns aktiviteten bara hos tenant A

  Scenario: En egen aktivitet kan ändras från ett datum
    Givet att tenant A har "Skicka underlag till revisorn" varje månad från "2027-01-31"
    När intervallet ändras till kvartal från "2027-04-01" med nästa datum "2027-06-30"
    Så infaller den "2027-01-31", "2027-02-28", "2027-03-31" och "2027-06-30" fram till juli

  Scenario: Ett beviljat anstånd ger en egen dag bredvid lagens
    Givet en session för tenant A med momsen för "2027-Q1" senast "2027-05-12"
    När den får den egna dagen "2027-06-14" med anledningen "beviljat anstånd"
    Och kalendern visas den "2027-05-20"
    Så har den status "kommande", den egna dagen "2027-06-14" och lagens dag "2027-05-12"

  Scenario: Den egna dagen kan tas bort
    Givet att momsen för "2027-Q1" har en egen dag i tenant A
    När den egna dagen tas bort
    Så gäller lagens dag igen

  Scenario: En ändrad uppgift om bolaget ändrar kalendern
    Givet att tenant A är arbetsgivare
    När företagsprofilen ändras så att bolaget inte är arbetsgivare från "2027-07-01"
    Så är den sista arbetsgivardeklarationen den för "2027-06"

  Scenario: En lagstyrd aktivitet kan inte avslutas
    Givet en session för tenant A med kvartalsmoms
    När aktiviteten "moms" avslutas
    Så underkänns det och momsen finns kvar i kalendern

  Scenario: En saknad momsperiod ger en fråga, inte ett datum
    Givet en session för ett momsregistrerat bolag utan angiven momsperiod
    När kalendern visas
    Så anger svaret att momsperioden saknas och hänvisar till onboardingen

  Scenario: Kalenderverktygen tar inget tenant-id
    Givet listan över MCP-verktyg
    När parametrarna granskas
    Så har inget verktyg en parameter för tenant

  Scenario: Ett ärende kopplas till en aktivitet
    Givet ett öppet ärende med nummer 12 i tenant A
    Och momsdeklarationen för oktober i kalendern för tenant A
    När användaren kopplar ärende 12 till den
    Så visar kalendern ärende 12 med titel och status vid momsdeklarationen för oktober

  Scenario: Ett annat bolags ärende går inte att koppla
    Givet att ärende 12 bara finns i tenant B
    När användaren kopplar ärende 12 till en aktivitet i tenant A
    Så säger svaret att ärendet inte finns
    Och ingen koppling sparas
