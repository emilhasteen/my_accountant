# language: sv
Egenskap: Blankettkompetens sparas versionerat och gemensamt för alla bolag

  Scenario: Ett förslag gäller inte förrän det är sparat
    Givet ett förslag till definition av "ink2 4.6a"
    När "ink2 4.6a" läses för perioden "2026P4"
    Så finns ingen definition

  Scenario: Ett godkänt förslag sparas med vem, när och varför
    Givet ett förslag till definition av "ink2 4.6a" med ett resonemang
    När Emil godkänner förslaget
    Så finns version 1 av "ink2 4.6a"
    Och versionen visar resonemanget, källan, vem som godkände och när

  Scenario: En ändring blir en ny version
    Givet version 1 av "ink2 4.3c"
    När en ny definition godkänns
    Så gäller version 2
    Och version 1 finns kvar i historiken

  Scenario: Ett förslag som bygger på en gammal version sparas inte
    Givet två förslag som båda bygger på version 1 av "ink2 4.3c"
    Och att det första är godkänt
    När det andra godkänns
    Så blir felet "STALE"

  Scenario: Kompetensen är gemensam för alla bolag
    Givet en definition av "ink2 1.1" som sparats i en session för ett bolag
    När "ink2 1.1" läses i en session för ett annat bolag
    Så är definitionen densamma

  Scenario: Appens roll kan inte skriva över historiken
    Givet version 1 av "ink2 1.1"
    När rollen "app" försöker ändra eller radera versionen
    Så nekar databasen

  Scenario: En period som inte är kontrollerad ger ett fel
    Givet att "INK2" är kontrollerad till och med perioden "2026P4"
    När "ink2 1.1" läses för perioden "2027P1"
    Så blir felet "NOT_VERIFIED"

  Scenario: Arkivet går att återskapa ur en export
    Givet ett arkiv med definitioner i flera versioner
    När det exporteras och läses in i en tom databas
    Så är definitionerna och historiken desamma
