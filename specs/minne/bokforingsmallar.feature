# language: sv
Egenskap: Mallar växer ur instruktioner och godkännanden och går att stänga av

  Scenario: En instruktion som gäller framöver blir en mall
    Givet en elräkning från "Elbolaget AB" med instruktionen "60 % verkstaden, resten privat"
    När Emil svarar att instruktionen gäller framöver
    Så finns en aktiv mall för "Elbolaget AB" med 60 % kostnad och 40 % eget uttag
    Och pekar mallen på instruktionen

  Scenario: En instruktion för bara den här gången blir ingen mall
    Givet en elräkning från "Elbolaget AB" med instruktionen "allt privat"
    När Emil svarar att instruktionen bara gäller den här gången
    Så är instruktionen sparad
    Och finns ingen mall för "Elbolaget AB"

  Scenario: Tre likadana godkännanden ger ett mallförslag
    Givet tre bokförda verifikationer från leverantören "Kontorsgrossisten AB" med kontot 6110
    När agenten ser mönstret
    Så föreslår den en mall som Emil kan godkänna

  Scenario: En rättelse i Fortnox väger tyngre än appens förslag
    Givet tre godkända förslag på kontot 6110 för "Kontorsgrossisten AB"
    Och att en av verifikationerna har rättats till kontot 5410 i Fortnox
    När kopian har hämtats från Fortnox
    Så räknas bara två verifikationer på 6110
    Och föreslås ingen mall

  Scenario: Ett mallförslag används inte förrän det är godkänt
    Givet en föreslagen mall för "Kontorsgrossisten AB"
    När ett nytt underlag från leverantören konteras
    Så hänvisar förslaget inte till mallen

  Scenario: En avstängd mall används inte
    Givet en avstängd mall för "Kontorsgrossisten AB"
    När ett nytt underlag från leverantören konteras
    Så hänvisar förslaget inte till mallen

  Scenario: En avvikande instruktion ändrar inte mallen tyst
    Givet en aktiv mall i version 1 för "Elbolaget AB" med 60 % kostnad
    När Emil ger instruktionen "70 % verkstaden" på en ny elräkning
    Så visas skillnaden mellan 60 % och 70 %
    Och är version 1 fortfarande aktiv tills Emil har svarat

  Scenario: Ett undantag lämnar mallen orörd
    Givet en aktiv mall i version 1 för "Elbolaget AB" med 60 % kostnad
    Och instruktionen "70 % verkstaden" på en ny elräkning
    När Emil svarar att instruktionen bara gäller den här gången
    Så är version 1 fortfarande aktiv

  Scenario: En ändring framöver blir en ny version
    Givet en aktiv mall i version 1 för "Elbolaget AB" med 60 % kostnad
    Och instruktionen "70 % verkstaden" på en ny elräkning
    När Emil svarar att instruktionen gäller framöver
    Så är version 2 aktiv med 70 % kostnad
    Och finns version 1 kvar oförändrad

  Scenario: Varje köp på en kreditkortsfaktura matchas för sig
    Givet en mall för kortköp hos "Bensinmacken" och ingen mall för "Bokhandeln"
    När en kreditkortsfaktura med ett köp hos vardera konteras
    Så används mallen för köpet hos "Bensinmacken"
    Och hittas ingen mall för köpet hos "Bokhandeln"

  Scenario: Kännetecknet skiljer två elräkningar från samma bolag
    Givet en mall för "Elbolaget AB" med anläggningsnumret "111"
    Och en annan mall för "Elbolaget AB" med anläggningsnumret "222"
    När en elräkning med anläggningsnumret "222" konteras
    Så används mallen för "222"

  Scenario: Två lika specifika mallar ger en fråga
    Givet två aktiva mallar som matchar samma underlag lika väl
    När underlaget konteras
    Så används ingen av dem
    Och får Emil välja

  Scenario: En mall syns inte för en annan tenant
    Givet en aktiv mall för "Elbolaget AB" hos tenant A
    När tenant B konterar en elräkning från "Elbolaget AB"
    Så hittas ingen mall
