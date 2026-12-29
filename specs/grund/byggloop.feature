# language: sv
# Nod: grund/byggloop. Källa: designdokumentet, avsnittet "Byggloopen: så byggs appen".
Egenskap: Byggloopen väljer, låser och stoppar noder

  Scenario: Loopen väljer bara noder som är klara för bygg och har byggda beroenden
    Givet en graf där "a" är byggd, "b" är klar för bygg och beror på "a", och "c" är klar för bygg och beror på "b"
    När loopen väljer 2 noder
    Så väljs bara "b"

  Scenario: Idéer och utkast byggs aldrig
    Givet en nod "x" med status "idé" och en nod "y" med status "utkast"
    När loopen väljer 2 noder
    Så väljs ingen nod

  Scenario: En lista med idéer blir en spec per rad
    Givet raderna "Exportera SIE-fil" och "Påminn om obokade kvitton"
    När idéerna läggs till i området "mcp"
    Så finns 2 specar med status "idé" i "specs/mcp"
    Och grafen är giltig

  Scenario: En nod med öppna frågor kan inte vara klar för bygg
    Givet en nod "x" med status "klar för bygg" som har öppna frågor
    När grafen kontrolleras
    Så rapporteras "öppna frågor"

  Scenario: En cykel fäller grafen
    Givet en graf där "a" beror på "b" och "b" beror på "a"
    När grafen kontrolleras
    Så rapporteras "cykel"

  Scenario: Parallella loopar rör aldrig samma filer
    Givet två noder klara för bygg som båda äger "src/my_accountant/ledger/"
    När loopen väljer 2 noder
    Så väljs 1 nod

  Scenario: En ensam nod körs utan sällskap
    Givet en nod "schema" märkt ensam och en nod "api", båda klara för bygg
    Och att "api" redan körs
    När loopen väljer 2 noder
    Så väljs ingen nod

  Scenario: Två loopar kan inte reservera samma nod
    Givet en nod "a" klar för bygg utan beroenden
    När två loopar reserverar en nod var
    Så får bara den första loopen "a"

  Scenario: Byggaren kan inte flytta målstolparna
    Givet ett byggvarv för noden "karna/pengar" i fas "implementation"
    När byggaren försöker ändra "specs/karna/pengar.md"
    Så stoppas ändringen

  Scenario: Testerna låses efter godkännandet
    Givet ett byggvarv för noden "karna/pengar" i fas "implementation"
    När byggaren försöker ändra "tests/ledger/test_money.py"
    Så stoppas ändringen

  Scenario: I testfasen skrivs bara tester
    Givet ett byggvarv för noden "karna/pengar" i fas "tester"
    När byggaren försöker ändra "src/my_accountant/ledger/money.py"
    Så stoppas ändringen

  Scenario: Tredje röda varvet stoppar loopen
    Givet en reserverad nod "a"
    När grinden är röd 3 gånger
    Så är noden i fas "fast" och loopen frågar dig

  Scenario: En kontextfil över budget fäller grinden
    Givet en kontextfil "docs/lång.md" med 201 rader
    När storleksbudgeten kontrolleras
    Så rapporteras "docs/lång.md"

  Scenario: Föräldralös kod fäller grinden
    Givet filen "src/my_accountant/orphan.py" som ingen nod äger
    När driften kontrolleras
    Så rapporteras "src/my_accountant/orphan.py"

  # ADR 0018
  Scenariomall: Kod som kan skriva till Fortnox fäller grinden
    Givet filen "<fil>" med koden "<kod>"
    När läsningen från Fortnox kontrolleras
    Så rapporteras "<fil>"

    Exempel:
      | fil                                | kod                                               |
      | src/my_accountant/fortnox/client.py | http.post(url)                                   |
      | src/my_accountant/fortnox/client.py | http.request('PUT', url)                         |
      | src/my_accountant/fortnox/client.py | method = 'delete'                                |
      | src/my_accountant/fortnox/fetch.py  | import httpx2                                    |
      | src/my_accountant/fortnox/auth.py   | url = 'https://api.fortnox.se/3/vouchers'        |
      | src/my_accountant/mcp/tools.py      | url = 'https://api.fortnox.se/3/vouchers'        |
      | src/my_accountant/mcp/tools.py      | from my_accountant.fortnox.auth import token     |
      | src/my_accountant/mcp/tools.py      | import fortnox_sdk                               |
      | drift/skicka.py                     | url = 'https://api.fortnox.se/3/vouchers'        |

  Scenariomall: Kod som bara läser från Fortnox går igenom
    Givet filen "<fil>" med koden "<kod>"
    När läsningen från Fortnox kontrolleras
    Så rapporteras inget

    Exempel:
      | fil                                | kod                                               |
      | src/my_accountant/fortnox/client.py | http.get('https://api.fortnox.se/3/vouchers')    |
      | src/my_accountant/fortnox/auth.py   | http.post('https://apps.fortnox.se/oauth-v1/token') |
      | src/my_accountant/mcp/tools.py      | http.post('https://example.com')                 |
