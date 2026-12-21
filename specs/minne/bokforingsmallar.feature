# language: sv
# Utkast.
Egenskap: Mallar växer ur godkännanden och går att stänga av

  Scenario: Tre likadana godkännanden ger ett mallförslag
    Givet tre godkända verifikationer från leverantören "Kontorsgrossisten AB" med kontot 6110
    När agenten ser mönstret
    Så föreslår den en mall som Emil kan godkänna

  Scenario: En avstängd mall används inte
    Givet en avstängd mall för "Kontorsgrossisten AB"
    När ett nytt underlag från leverantören konteras
    Så hänvisar förslaget inte till mallen
