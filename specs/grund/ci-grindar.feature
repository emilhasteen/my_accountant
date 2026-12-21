# language: sv
Egenskap: CI fäller osäkra och svagt testade ändringar

  Scenario: Mutationspoäng under tröskeln fäller grinden
    Givet ett mutmut-resultat med 85 dödade av 100 mutanter i "src/my_accountant/ledger/"
    När mutationsgrinden körs
    Så är grinden röd och anger "85 %" och tröskeln "90 %"

  Scenario: Mutationspoäng på tröskeln går igenom
    Givet ett mutmut-resultat med 90 dödade av 100 mutanter i "src/my_accountant/ledger/"
    När mutationsgrinden körs
    Så är grinden grön

  Scenario: Utan kärna hoppas mutationssteget över
    Givet att "src/my_accountant/ledger/" inte finns
    När mutationsgrinden körs
    Så är grinden grön och anger att steget hoppades över

  Scenario: Säkerhetsflödet kör gitleaks och semgrep
    Givet arbetsflödet ".github/workflows/sakerhet.yml"
    När det läses
    Så startar det på "pull_request" och "merge_group"
    Och har det ett steg för gitleaks och ett för semgrep
