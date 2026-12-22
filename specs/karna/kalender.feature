# language: sv
# Datumen är kontrollerade mot lagtexten och Skatteverkets webbplats i december 2026.
Egenskap: Kalendern räknar fram bolagets återkommande aktiviteter

  # SFL 26 kap. 26 §
  Abstrakt Scenario: Kvartalsmoms förfaller i andra månaden efter kvartalet
    Givet ett aktiebolag med kvartalsmoms
    När aktiviteten "moms" för "<kvartal>" beräknas
    Så är sista dagen "<datum>"

    Exempel:
      | kvartal | datum      |
      | 2027-Q1 | 2027-05-12 |
      | 2027-Q2 | 2027-08-17 |
      | 2027-Q3 | 2027-11-12 |

  # SFL 26 kap. 26 §, lagen (1930:173) 2 §
  Abstrakt Scenario: Arbetsgivardeklarationen flyttas till nästa vardag
    Givet ett aktiebolag som är arbetsgivare med högst 40 mnkr i omsättning
    När aktiviteten "arbetsgivardeklaration" för "<månad>" beräknas
    Så är sista dagen "<datum>"

    Exempel:
      | månad   | datum      |
      | 2026-12 | 2027-01-18 |
      | 2027-01 | 2027-02-12 |
      | 2027-05 | 2027-06-14 |
      | 2027-07 | 2027-08-17 |

  # SFL 26 kap. 30 §, lagen (1930:173) 2 §
  Scenario: Påsken flyttar fristen för ett större bolag
    Givet ett aktiebolag som är arbetsgivare med över 40 mnkr i omsättning
    När aktiviteten "arbetsgivardeklaration" för "2027-02" beräknas
    Så är sista dagen "2027-03-30"

  # ABL 7 kap. 10 §
  Scenario: Årsstämman följer räkenskapsårets slut
    Givet ett aktiebolag med räkenskapsår som slutar "2026-12-31"
    När aktiviteten "årsstämma" beräknas
    Så är sista dagen "2027-06-30"

  # BFL 6 kap. 7 §
  Scenario: En enskild firmas årsbokslut ska vara klart inom sex månader
    Givet en enskild firma med räkenskapsår som slutar "2026-12-31"
    När aktiviteten "årsbokslut" beräknas
    Så är sista dagen "2027-06-30"

  Scenario: En enskild firma utan anställda har inga bolagsaktiviteter
    Givet en enskild firma som inte är arbetsgivare
    När kalendern för 2027 beräknas
    Så saknas "årsstämma", "årsredovisning" och "arbetsgivardeklaration"

  # SFL 26 kap. 26 §
  Scenario: Bolag med olika momsperiod får olika många momsaktiviteter
    Givet ett aktiebolag med månadsmoms, ett med kvartalsmoms och ett med årsmoms
    När momsaktiviteterna för perioder som slutar under 2027 beräknas för vart och ett
    Så är de 12, 4 och 1 till antalet

  Scenario: Ett byte av momsperiod gäller från sitt startdatum
    Givet ett aktiebolag med kvartalsmoms som byter till månadsmoms "2027-07-01"
    När momsaktiviteterna för perioder som slutar under 2027 beräknas
    Så gäller de 2 första kvartal och de 6 följande månader

  Scenario: En egen aktivitet återkommer på månadens sista dag
    Givet den egna aktiviteten "Skicka underlag till revisorn" varje månad från "2027-01-31"
    När kalendern för "2027-01-01" till "2027-03-31" beräknas
    Så infaller den "2027-01-31", "2027-02-28" och "2027-03-31"

  Scenario: En saknad uppgift ger ett fel i stället för ett gissat datum
    Givet ett momsregistrerat aktiebolag utan angiven momsperiod
    När kalendern för 2027 beräknas
    Så underkänns den med felet "INCOMPLETE_PROFILE" för fältet "vat_periods"
