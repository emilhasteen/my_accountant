---
id: fortnox/sie-export
titel: Exportera godkända verifikationer som SIE-fil
status: klar för bygg
beroenden: [data/schema, api/grund, api/webbinloggning, minne/foretagsprofil, mcp/server, fortnox/hamtning, karna/konteringstabell]
äger:
  - src/my_accountant/fortnox/sie_export.py
  - src/my_accountant/fortnox/fetch.py
  - src/my_accountant/mcp/sie_export_tools.py
  - migrations/versions/*_sie_export.py
  - tests/fortnox/test_sie_export.py
kontext:
  - docs/adr/0018-appen-skriver-aldrig-till-fortnox.md
  - docs/adr/0015-appen-ar-aldrig-master.md
  - docs/adr/0020-filen-och-konteringen-ar-allt-appen-lamnar.md
  - specs/data/schema.md
ensam: true
---

# SIE-export

## Mål

Emil ber Claude om en SIE-fil med de godkända verifikationer som väntar i kön. Han får
filen och ser konteringen i chatten, och läser själv in filen i Fortnox. Appen skriver
aldrig till Fortnox (ADR 0018 och 0020). När hämtningen
hittar verifikationen i Fortnox får den sitt nummer och lämnar kön.

## Checklista

- Vem: Emil via Claude, med rollen ansvarig.
- Startar: ett verktygsanrop. Inget exporteras av sig självt eller enligt
  ett schema.
- Bolagsformer och bokföringsmetod: samma för alla.
- Lagregler: BFL 5 kap. 7 § (verifikationens innehåll) och 11 § (vem som exporterade vad
  och när).
- Oåterkalleligt: inget i appen. Inläsningen i Fortnox gör Emil.
- Test: filen läses tillbaka av en oberoende SIE-läsare och ger samma verifikationer på
  öret, och samma rader som konteringen i svaret. Egenskapstest: slumpade verifikationer balanserar i filen. Slutprov: Emil läser in
  en fil i ett testbolag i Fortnox.
- Hänger ihop med: ärenden (ett ärende om bokföringen är klart först när verifikationen
  finns i Fortnox), läsverktygen (`pa_vag_till_fortnox`) och underlagen
  (`fortnox/underlag`).

## Gränssnitt

- Filen är SIE typ 4I enligt SIE-gruppens format 4C: teckentabell PC8 (CP437), `#FLAGGA 0`,
  debet som positivt och kredit som negativt belopp, konton deklarerade med `#KONTO`.
- Ett tecken som inte finns i CP437 stoppar aldrig exporten tyst: svaret säger vad som har
  bytts ut och i vilken verifikation.
- En fil gäller ett bolag och ett räkenskapsår. Bolagets namn står i filnamnet och överst i
  svaret (ADR 0021).
- Verifikationerna får serien `A` och inget nummer. Fortnox sätter numret.
- Räkenskapsår och låsta perioder kommer ur kopian. Har inget hämtats blir felet
  `NOT_FETCHED`. Exporten hämtar aldrig själv från Fortnox. Svaret säger när kopian
  senast hämtades, och att en period som har låsts därefter inte syns. En verifikation vars period har låsts efter godkännandet följer inte med,
  och svaret säger vilken och varför.
- Emil får en länk från Claude. Den öppnas i webbläsaren, kräver inloggning och rollen
  ansvarig i bolaget, och slutar gälla efter 15 minuter. Filen skickas aldrig som text i
  chatten, där teckentabellen kan gå förlorad.
- Verifikationens text i filen slutar med en kort referens i vanliga parenteser, unik i
  bolaget. Hakparenteser används aldrig i filen: `[` och `]` blir `(` och `)`. Texten är
  högst 100 tecken med referensen, och det är beskrivningen som kortas. Hämtningen känner
  igen referensen och anropar `Outbox.confirm` med numret från Fortnox.
- En export sparas: vilka verifikationer, vem och när. Samma export kan hämtas igen och är
  då samma fil, byte för byte. En verifikation som redan är exporterad följer inte med i
  nästa fil om Emil inte ber om det.
- En exporterad verifikation som inte har dykt upp i Fortnox visas som väntande, med
  dagen den exporterades, tills Emil säger att den ska bort. Raden i kön tas aldrig bort
  utan markeras som återkallad, med vem och när (BFL 5 kap. 11 §).
- Svaret påminner om att en import i Fortnox bara går att ångra tills något annat har
  bokförts i serie A.
- Finns samma referens två gånger i Fortnox får Emil veta det. Appen rättar inget.
- Appen räknar inte med att Fortnox stoppar något eller förklarar vad som är fel. Låsta
  perioder, balans och konton kontrolleras därför innan filen skapas.
- Svaret har konteringen för varje verifikation i filen, som Claude visar som en tabell:
  bokföringsdag, texten med referensen, och för varje rad konto, kontonamn, debet och
  kredit, med summan sist. `karna/konteringstabell` tar fram den ur samma verifikationer
  som filen, så att de aldrig skiljer sig åt. Kontonamnen kommer ur kopian; saknas ett namn sägs det.
- Svaret säger också vilka underlag Emil ska bifoga i Fortnox.

## Utanför

- Att läsa SIE-filer och jämföra dem med Fortnox (`fortnox/sie-avstamning`).
- Att exportera hela bokföringen till revisorn. Den filen tar Emil ut ur Fortnox.

## Prov i ett testbolag i Fortnox (2026-12-29)

- Bekräftat i SIE-exporter ur testbolaget: typ 4I med serie A och tomt nummer går in, och
  Fortnox sätter nästa nummer i serien. Fyra verifikationer i samma fil kom in med exakt
  samma konton, belopp, datum och text, även å, ä, ö, öresbelopp och en text på 100 tecken
  med hel referens. `[TEST05]` hade blivit `(TEST05)`.
- En inläst fil är inte bokförd förrän importen har slutförts i Fortnox. Svaret till Emil
  säger det, och att kontrollera att numren syns i serie A.
- Fortnox felmeddelande vid en stoppad fil är generellt. Varför två testfiler stoppades är
  inte utrett. Båda hade hakparenteser, som appen aldrig skriver.
- Inte provat: om Fortnox stoppar en låst period eller samma fil två gånger. Appen bygger
  inte på det.
