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

  Scenario: Ett fält förlängs när nästa års värde finns
    Givet version 1 av "ink2 4.6a" som gäller beskattningsår som går ut 2025
    När en definition som gäller 2025 till 2026 godkänns
    Så gäller version 2 för perioderna "2025P4" och "2026P4"

  Scenario: Den ersatta versionen kommer inte tillbaka av sig själv
    Givet version 1 och version 2 av "ink2 4.3c"
    När version 2 dras tillbaka
    Så finns ingen definition av "ink2 4.3c"
    Och båda versionerna finns kvar i historiken

  Scenario: Kärnan får allt som gäller just nu
    Givet en blankett, ett fält i två versioner och en skatteparameter
    När kärnans arkiv hämtas
    Så innehåller det blanketten, fältets senaste version och skatteparametern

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
