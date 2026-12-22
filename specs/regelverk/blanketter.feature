# language: sv
# Utkast.
Egenskap: Varje fält på en blankett har en unik nyckel, en källa och en giltighet

  Abstrakt Scenario: Nyckeln skrivs på ett sätt
    När nyckeln "<skriven>" tolkas
    Så är den "<nyckel>"

    Exempel:
      | skriven    | nyckel    |
      | INK2 1.1   | ink2 1.1  |
      | ink2 1.1   | ink2 1.1  |
      | INK2 1.6 a | ink2 1.6a |
      | INK2S 4.15 | ink2 4.15 |

  Scenario: Samma punkt på två blanketter är två fält
    När nycklarna "INK2 1.1" och "INK4 1.1" tolkas
    Så är de olika fält

  Scenario: Hela INK2 sidan 1 finns i arkivet
    När fälten i delen "INK2" för perioden "2025P4" läses
    Så finns punkterna 1.1 till 1.5, 1.6a, 1.6b, 1.7a, 1.7b och 1.8 till 1.16
    Och varje fält har rubrik, ursprung, anvisning och källa

  # SKV 294 utgåva 25, punkt 1.16
  Abstrakt Scenario: Ett fält kan byta innebörd mellan perioder
    När "ink2 1.16" läses för perioden "<period>"
    Så gäller fältet "<innehåll>" i enheten "<enhet>" med taket <tak>

    Exempel:
      | period | innehåll    | enhet | tak    |
      | 2026P2 | förnybar el | kWh   | 30000  |
      | 2026P4 | gåva        | kr    | 800000 |

  # Inkomstskattelagen 30 kap. 6 a §
  Abstrakt Scenario: En parameter följer året då beskattningsåret går ut
    När statslåneräntan för ett beskattningsår som går ut "<slut>" läses
    Så är den "<ränta>" procent

    Exempel:
      | slut       | ränta |
      | 2025-12-31 | 1,96  |
      | 2026-06-30 | 2,55  |

  Scenario: En period som inte är kontrollerad ger ett fel
    Givet att "INK2" är kontrollerad till och med perioden "2026P4"
    När "ink2 1.1" läses för perioden "2027P1"
    Så blir felet "NOT_VERIFIED"

  Scenario: Två poster för samma fält får inte överlappa
    Givet två poster för "ink2 1.16" som båda gäller "2026P4"
    När arkivet kontrolleras
    Så underkänns det med nyckeln "ink2 1.16"

  Scenario: Blanketten pekar på sin frist
    När blanketten "INK2" läses
    Så pekar den på fristen "R-FRIST-10" som finns i "regelverk/frister.md"
