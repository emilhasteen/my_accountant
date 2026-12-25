# language: sv
Egenskap: Profilen ändras bara genom godkända förslag

  Scenario: Ett förslag till ändring gäller inte innan det är godkänt
    Givet en profil i version 3
    När en ändring föreslås
    Så är version 3 fortfarande den gällande
    Och när Emil godkänner är version 4 den gällande

  Scenario: Ett avvisat förslag ändrar ingenting
    Givet en profil i version 3 med ett förslag till ändring
    När Emil avvisar förslaget
    Så är version 3 fortfarande den gällande

  Scenario: Den första profilen måste vara fullständig
    Givet ett aktiebolag utan profil
    När en profil utan momsperiod föreslås
    Så underkänns den med felet "INCOMPLETE_PROFILE" för fältet "vat_period"

  # BFL 3 kap. 1 §
  Scenario: En enskild firma har kalenderår som räkenskapsår
    Givet en enskild firma
    När en profil med räkenskapsår som slutar i juni föreslås
    Så underkänns den med hänvisning till "BFL 3 kap. 1 §"

  Scenario: En ny momsperiod gäller från sitt startdatum
    Givet ett bolag med kvartalsmoms
    När månadsmoms från "2027-07-01" godkänns
    Så gäller kvartalsmoms "2027-06-30" och månadsmoms "2027-07-01"

  Scenario: Ett förslag som bygger på en gammal version kan inte godkännas
    Givet två förslag till ändring av samma version
    När Emil godkänner det ena och sedan det andra
    Så underkänns det andra med felet "OUTDATED_PROPOSAL"

  Scenario: Fortnox gäller när räkenskapsåret skiljer sig
    Givet en profil med räkenskapsår som slutar i december
    Och ett räkenskapsår i Fortnox som slutar "2027-06-30"
    När profilen jämförs med Fortnox
    Så visas skillnaden och profilen är oförändrad

  Scenario: Ett bolag ser aldrig ett annat bolags profil
    Givet två bolag med varsin profil
    När det ena bolagets profil läses
    Så syns bara dess egna uppgifter
