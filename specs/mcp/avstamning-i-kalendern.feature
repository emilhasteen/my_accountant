# language: sv
Egenskap: Månadens avstämning finns i kalendern

  Scenario: Avstämningen återkommer varje månad
    Givet ett bolag som stämmer av 1930 varje månad från "2027-01-01"
    När kalendern för "2027-01-01" till "2027-04-30" visas
    Så finns en "avstämning" för "2027-01", "2027-02" och "2027-03"

  Abstrakt Scenario: Månaden ska vara avstämd sista dagen i nästa månad
    Givet ett bolag som stämmer av 1930 varje månad från "2027-01-01"
    När aktiviteten "avstämning" för "<månad>" beräknas
    Så är sista dagen "<datum>"

    Exempel:
      | månad   | datum      |
      | 2027-01 | 2027-02-28 |
      | 2027-03 | 2027-04-30 |
      | 2027-12 | 2028-01-31 |

  Scenario: Aktiviteten blir klar när allt är godkänt
    Givet att två av tre avstämningar för januari är godkända
    När Emil godkänner den tredje
    Så är "avstämning" för "2027-01" klar

  Scenario: Aktiviteten öppnas igen när ett underlag ändras
    Givet att "avstämning" för "2027-01" är klar
    När ett nytt kontoutdrag för januari läses in
    Så är "avstämning" för "2027-01" inte klar

  Scenario: Ett bolag utan avstämningskonton har ingen avstämning
    Givet ett bolag utan avstämningskonton
    När kalendern visas
    Så saknas "avstämning"

  Scenario: Listan för alla bolag visar inga saldon
    Givet ett bolag med en avvikelse på "1 250,00" för januari
    När kalendern för alla bolag visas
    Så visas hur många avstämningar som är klara men inget belopp och inget konto
