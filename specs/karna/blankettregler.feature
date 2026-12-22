# language: sv
Egenskap: Ett blankettfält har en unik nyckel och en regel som kärnan kan pröva

  Abstrakt Scenario: Nyckeln skrivs på ett sätt
    När nyckeln "<skriven>" tolkas
    Så är den "<nyckel>"

    Exempel:
      | skriven    | nyckel    |
      | INK2 1.1   | ink2 1.1  |
      | INK2 1.6 a | ink2 1.6a |
      | INK2S 4.15 | ink2 4.15 |
      | NE R1      | ne r1     |

  Scenario: Samma punkt på två blanketter är två fält
    När nycklarna "INK2 1.1" och "INK4 1.1" tolkas
    Så är de olika fält

  Abstrakt Scenario: Perioden följer när beskattningsåret går ut
    När beskattningsåret går ut "<slut>"
    Så är perioden "<period>"

    Exempel:
      | slut       | period |
      | 2026-04-30 | 2026P1 |
      | 2026-06-30 | 2026P2 |
      | 2026-08-31 | 2026P3 |
      | 2025-12-31 | 2025P4 |

  # Inkomstskattelagen 30 kap. 6 a §
  Abstrakt Scenario: En regel med parameter räknas ut
    Givet en regel för "ink2 4.6a": ingående periodiseringsfonder gånger statslåneräntan
    Och ingående periodiseringsfonder på 100000 kr
    När regeln räknas för ett tolv månader långt beskattningsår som går ut "<slut>"
    Så blir fältet <belopp> kr

    Exempel:
      | slut       | belopp |
      | 2025-12-31 | 1960   |
      | 2026-06-30 | 2550   |

  # SKV 294 utgåva 25, punkt 1.16
  Scenario: Ett fält kan byta innebörd mellan perioder
    Givet att "ink2 1.16" är förnybar el i kWh till och med "2026P3"
    Och att "ink2 1.16" är gåvor i kr från "2026P4"
    När definitionerna prövas
    Så godkänns båda

  Scenario: Två definitioner får inte gälla samtidigt
    Givet två definitioner av "ink2 1.16" som båda gäller "2026P4"
    När definitionerna prövas
    Så blir felet "OVERLAPPING_VALIDITY"

  Scenario: Ett räkneexempel som inte stämmer stoppar definitionen
    Givet en regel för "ink2 4.6a" med ett räkneexempel där svaret är fel
    När definitionen prövas
    Så blir felet "EXAMPLE_MISMATCH" med kärnans svar och exemplets svar

  Scenario: En definition utan källa underkänns
    Givet en definition av "ink2 4.3c" utan källa
    När definitionen prövas
    Så blir felet "MISSING_SOURCE"

  Scenario: Arkivet kan byggas i valfri ordning
    Givet att "ink2 4.15" finns i blankettens index men inte är definierat
    Och en definition av "ink2 1.1" som hämtar "ink2 4.15"
    När definitionen prövas
    Så godkänns den
    Och "ink2 4.15" listas som en lucka

  Abstrakt Scenario: Ett fält räknas ut ur flera andra fält
    Givet en regel för "x 43": summan av "x 22" och "x 55" delat på "x 1"
    Och att "x 22" är <22>, "x 55" är <55> och "x 1" är <1>
    När regeln räknas
    Så blir "x 43" <43>
    Och regeln skrivs "(x 22 + x 55) / x 1"

    Exempel:
      | 22  | 55  | 1 | 43  |
      | 100 | 200 | 3 | 100 |
      | 100 | 100 | 3 | 66  |

  Scenario: Division med noll ger ett fel
    Givet en regel för "x 43": summan av "x 22" och "x 55" delat på "x 1"
    Och att "x 1" är 0
    När regeln räknas
    Så blir felet "DIVISION_BY_ZERO"

  Scenario: Det syns vilka fält som påverkas av en ändring
    Givet att "ink2 4.15" bygger på "ink2 4.3c"
    Och att "ink2 1.1" hämtar "ink2 4.15"
    När fälten som bygger på "ink2 4.3c" listas
    Så är de "ink2 4.15" och "ink2 1.1"

  Scenario: Fält som beror på varandra i en ring underkänns
    Givet att "ink2 1.1" hämtar "ink2 4.15"
    Och en definition av "ink2 4.15" som hämtar "ink2 1.1"
    När definitionen prövas
    Så blir felet "CYCLE"
