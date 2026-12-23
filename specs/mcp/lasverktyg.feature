# language: sv
Egenskap: Frågor om bokföringen besvaras ur kopian av Fortnox

  Scenario: Saldo på ett resultatkonto
    Givet att verifikationerna i år har 12 500,00 i debet på konto 5010
    När verktyget för saldo anropas med "5010"
    Så är kontots saldo "12 500,00"
    Och visar svaret räkenskapsåret och när kopian hämtades

  Scenario: Ett balanskonto får en förändring, inte ett saldo
    Givet att verifikationerna i år har 12 500,00 i debet på konto 1930
    När verktyget för saldo anropas med "1930"
    Så är kontots förändring "12 500,00"
    Och säger svaret att ingående balans saknas
    Och har kontot inget saldo

  Scenario: Kärnan summerar ett kontointervall
    Givet att verifikationerna i år har 1 000,00 i debet på konto 5010 och 250,50 på konto 5410
    När verktyget för saldo anropas med "5000-5999"
    Så är intervallets saldo "1 250,50"

  Scenario: Ett intervall med både balans- och resultatkonton avvisas
    Givet en hämtad bokföring
    När verktyget för saldo anropas med "2000-3999"
    Så blir felet "MIXED_ACCOUNTS"

  Scenario: Saldo till och med en dag
    Givet en verifikation med 100,00 på konto 5010 den 31 januari och en den 1 februari
    När verktyget för saldo anropas med "5010" till och med den 31 januari
    Så är kontots saldo "100,00"

  # ADR 0009: Fortnox är master.
  Scenario: Det som är på väg till Fortnox räknas inte med men syns
    Givet att konto 5010 har saldot 100,00 och en godkänd verifikation på 40,00 väntar i kön
    När verktyget för saldo anropas med "5010"
    Så är kontots saldo "100,00"
    Och visas 40,00 som på väg till Fortnox

  Scenario: Inget har hämtats från Fortnox
    Givet ett bolag vars bokföring aldrig har hämtats
    När verktyget för saldo anropas med "5010"
    Så blir felet "NOT_FETCHED"

  Scenario: Sök på text och belopp
    Givet verifikationerna A1 "Hotell Malmö" på 1 200,00 och A2 "Hotell Lund" på 900,00
    När verktyget för sökning anropas med texten "hotell" och beloppet "1 200,00"
    Så är den enda träffen A1

  Scenario: Konto och belopp ska stå på samma rad
    Givet en verifikation med 1 000,00 på konto 5010, 250,00 på konto 2641 och 1 250,00 på konto 1930
    När verktyget för sökning anropas med konto 5010 och beloppet "250,00"
    Så finns ingen träff

  Scenario: Sökningen säger hur många träffar som finns
    Givet 25 verifikationer med texten "Kaffe"
    När verktyget för sökning anropas med texten "kaffe"
    Så visas 20 träffar med den senaste bokföringsdagen först
    Och är antalet 25

  # ADR 0015: underlagen finns i Fortnox.
  Scenario: Visa en verifikation
    Givet verifikationen A12 i kopian
    När verktyget för att visa en verifikation anropas med "A12"
    Så visas bokföringsdag, beskrivning och alla rader
    Och hänvisar svaret till Fortnox för underlaget

  Scenario: En verifikation som har försvunnit ur Fortnox
    Givet att A12 har hämtats och sedan försvunnit ur Fortnox
    När verktyget för att visa en verifikation anropas med "A12"
    Så blir felet "REMOVED_IN_FORTNOX"

  Scenario: Samma nummer i två räkenskapsår
    Givet verifikationen A1 i räkenskapsåren 2025 och 2026
    När verktyget för att visa en verifikation anropas med "A1" för 2025
    Så visas verifikationen från 2025

  Scenario: Två räkenskapsår som slutar samma kalenderår
    Givet räkenskapsår som slutar 2026-04-30 och 2026-12-31
    När verktyget för saldo anropas med "5010" för 2026
    Så blir felet "AMBIGUOUS_YEAR" med båda slutdagarna
    Och fungerar samma fråga för "2026-04-30"

  Scenario: Ett annat bolags bokföring syns inte
    Givet att A12 finns i bolag B men inte i bolag A
    När verktyget för att visa en verifikation anropas med "A12" i bolag A
    Så finns verifikationen inte

  Scenario: En läsare får använda läsverktygen
    Givet en revisor med rollen läsare
    När verktyget för saldo anropas med "5010"
    Så får revisorn ett svar

  Scenario: Läsverktygen tar inget tenant-id
    Givet listan över MCP-verktyg
    När parametrarna granskas
    Så har inget verktyg en parameter för tenant
