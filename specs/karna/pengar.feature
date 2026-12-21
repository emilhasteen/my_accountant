# language: sv
Egenskap: Belopp räknas exakt i öre

  Scenario: Ett belopp med kommatecken tolkas exakt
    Givet beloppet "12,50"
    När det tolkas
    Så är det 1250 öre

  Scenario: Flyttal är förbjudet
    När ett belopp skapas från flyttalet 0.1
    Så avvisas det med ett typfel

  Scenario: Summan av många små belopp är exakt
    Givet 10 belopp på "0,10"
    När de summeras
    Så är summan "1,00"

  Scenario: Halva öre avrundas bort från noll
    Givet decimaltalet "0,005"
    När det görs om till ett belopp
    Så är det 1 öre

  Scenario: Belopp visas på svenskt sätt
    Givet beloppet 123450 öre
    När det visas
    Så står det "1 234,50"
