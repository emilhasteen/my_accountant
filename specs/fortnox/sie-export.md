---
id: fortnox/sie-export
titel: Exportera godkända verifikationer som SIE-fil
status: utkast
beroenden: [data/schema, api/grund, minne/foretagsprofil, mcp/server]
äger:
  - src/my_accountant/fortnox/sie_export.py
  - src/my_accountant/mcp/sie_export_tools.py
  - migrations/versions/*_sie_export.py
  - tests/fortnox/test_sie_export.py
kontext:
  - docs/adr/0018-appen-skriver-aldrig-till-fortnox.md
  - docs/adr/0015-appen-ar-aldrig-master.md
  - specs/data/schema.md
ensam: true
---

# SIE-export

## Mål

Emil ber Claude om en SIE-fil med de godkända verifikationer som väntar i kön, och läser
själv in den i Fortnox. Appen skriver aldrig till Fortnox (ADR 0018). När hämtningen
hittar verifikationen i Fortnox får den sitt nummer och lämnar kön.

## Checklista

- Vem: Emil via Claude, med rollen ansvarig.
- Startar: ett verktygsanrop. Inget exporteras av sig självt.
- Bolagsformer och bokföringsmetod: samma för alla.
- Lagregler: BFL 5 kap. 7 § (verifikationens innehåll) och 11 § (vem som exporterade vad
  och när).
- Oåterkalleligt: inget i appen. Inläsningen i Fortnox gör Emil.
- Test: filen läses tillbaka av en oberoende SIE-läsare och ger samma verifikationer på
  öret. Egenskapstest: slumpade verifikationer balanserar i filen. Slutprov: Emil läser in
  en fil i ett testbolag i Fortnox.
- Hänger ihop med: ärenden (ett ärende om bokföringen är klart först när verifikationen
  finns i Fortnox), läsverktygen (`pa_vag_till_fortnox`) och underlagen
  (`fortnox/underlag`).

## Gränssnitt

- Filen är SIE typ 4I enligt SIE-gruppens format 4C: teckentabell PC8 (CP437), `#FLAGGA 0`,
  debet som positivt och kredit som negativt belopp, konton deklarerade med `#KONTO`.
- Ett tecken som inte finns i CP437 stoppar aldrig exporten tyst: svaret säger vad som har
  bytts ut och i vilken verifikation.
- En fil gäller ett bolag och ett räkenskapsår.
- Verifikationens text i filen har en kort referens som är unik i bolaget. Hämtningen
  känner igen den och anropar `Outbox.confirm` med numret från Fortnox.
- En export sparas: vilka verifikationer, vem och när. Samma export kan hämtas igen och är
  då samma fil, byte för byte. En verifikation som redan är exporterad följer inte med i
  nästa fil om Emil inte ber om det.
- Finns samma referens två gånger i Fortnox får Emil veta det. Appen rättar inget.
- Svaret räknar upp verifikationerna, summan och de underlag Emil ska bifoga i Fortnox.

## Utanför

- Att läsa SIE-filer och jämföra dem med Fortnox (`fortnox/sie-avstamning`).
- Att exportera hela bokföringen till revisorn. Den filen tar Emil ut ur Fortnox.

## Öppna frågor

1. Hur får du filen? A) en länk från Claude som kräver inloggning och slutar gälla efter
   en kort tid (rekommenderas), B) som text i chatten, som du själv sparar. B riskerar fel
   teckentabell och därmed fel å, ä och ö.
2. Vilken serie? A) en egen serie för det som kommer från appen (rekommenderas, då går det
   alltid att ångra en import som inget annat bokförts efter), B) samma serier som i dag.
3. Vad ska hända med en exporterad verifikation som inte har dykt upp i Fortnox?
   A) den visas som väntande tills du säger att den ska bort (rekommenderas), B) den följer
   med i nästa fil automatiskt.
4. Att verifiera i ett testbolag i Fortnox: att typ 4I tas emot, om Fortnox sätter numret
   när det saknas i filen, att texten med referensen kommer med, och vad som händer med en
   låst period.
5. Kön tar bara emot verifikationer inom räkenskapsår som har hämtats från Fortnox. Ska
   exporten vänta på `fortnox/hamtning`? A) ja (rekommenderas), B) nej, åren tas ur en
   SIE-fil från Fortnox så länge.
