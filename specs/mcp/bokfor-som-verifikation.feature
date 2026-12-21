# language: sv
# Utkast.
Egenskap: Ett nytt underlag bokförs som en tidigare verifikation

  Bakgrund:
    Givet verifikationen "A123" med raderna
      | konto | debet  | kredit | momskod | kostnadsställe |
      | 5410  | 800,00 |        |         | KONTOR         |
      | 2641  | 200,00 |        | 25      |                |
      | 1930  |        | 1000,00|         |                |

  Scenario: Konton och kostnadsställe kopieras, belopp och datum tas från underlaget
    Givet ett kvitto från samma leverantör daterat "2026-04-03" på "1 250,00" med 25 % moms
    När Emil ber om att bokföra kvittot som "A123"
    Så föreslås 5410 med "1 000,00" på kostnadsstället "KONTOR", 2641 med "250,00" och 1930 med "1 250,00" i kredit
    Och är förslagets datum "2026-04-03"
    Och pekar förslaget på referensen "A123"

  Scenario: Annan momssats flaggas
    Givet ett kvitto på "1 060,00" med 6 % moms
    När Emil ber om att bokföra kvittot som "A123"
    Så räknar kärnan momsen efter kvittot och varnar "annan momssats än A123"

  Scenario: Omvänd skattskyldighet flaggas
    Givet en faktura från ett EU-land utan svensk moms med omvänd skattskyldighet
    När Emil ber om att bokföra fakturan som "A123"
    Så varnar förslaget "omvänd skattskyldighet, A123 har det inte"
    Och bokförs ingen svensk ingående moms

  Scenario: Referens från en annan tenant avvisas
    Givet en verifikation "B9" som tillhör en annan tenant
    När Emil ber om att bokföra kvittot som "B9"
    Så avvisas det som att verifikationen inte finns

  Scenario: Kopplingen kan sparas som leverantörsmall
    Givet ett förslag efter "A123" som Emil har godkänt
    När verktyget erbjuder att spara en mall
    Och Emil tackar ja
    Så finns en aktiv leverantörsmall med konton och momskod från "A123"
