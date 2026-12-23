---
id: drift/server
titel: Appen körs på en server i Sverige som Claude når
status: utkast
beroenden: [mcp/server, mcp/arenden]
äger:
  - drift/**
  - src/my_accountant/admin.py
  - tests/drift/**
kontext: [docs/arkitektur.md, docs/adr/0008-egen-postgres-i-sverige.md, docs/adr/0012-extern-inloggning.md, docs/adr/0014-en-server-i-sverige.md]
ensam: false
---

# Drift

## Mål

Appen körs på en server i Sverige med en publik adress, så att Emil kan ansluta Claude
till sina bolag. Går servern sönder går allt som bara finns i appen att återställa ur en
säkerhetskopia, så som det var när kopian togs. UpCloud och Auth0 är förslag tills ADR 0014 är accepterad.

## Checklista

- Vem: Emil, som beställer, startar och uppdaterar. Claude ansluter.
- Startar: ett kommando på servern. Säkerhetskopian går på schema varje natt.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: berörs inte.
- Lagregler: uppgifter som kan vara räkenskapsinformation förvaras i Sverige, även i
  kopiorna (BFL 7 kap. 2 §, se ADR 0008).
- Oåterkalleligt: att återställa en kopia över en databas i drift och att radera kopior.
  Återställningen vägrar om databasen inte är tom. Att beställa, uppdatera
  och ändra i produktion kräver alltid Emils godkännande.
- Test: scenarierna körs mot samma containrar som i drift, utan leverantörens konto.

## Gränssnitt

- `drift/compose.yaml`: tre containrar. En webbserver med automatiskt certifikat, appen
  (`my_accountant.mcp.server:create`) och Postgres 17. Bara webbservern nås utifrån, på
  port 443 och på port 80 för certifikatet.
- Appen loggar in i databasen med en användare som bara har rollen `app`. Migreringar
  körs av en egen användare innan den nya versionen startar. Misslyckas de fortsätter den
  gamla versionen.
- Hemligheter ligger i en fil på servern som bara dess administratör kan läsa. De ligger
  aldrig i repot, som är publikt, och aldrig i loggen.
- `python -m my_accountant.admin bolag <namn>` lägger till ett bolag och skriver ut dess
  adress. `... medlem <bolag> <användar-id> <roll>` ger en användare en roll. Id:t är det
  som Claude visar i felet `NOT_A_MEMBER`. Kommandona körs på servern, aldrig av en LLM.
- `drift/kopiera`: en krypterad kopia av databasen varje natt till en annan plats i
  Sverige. Nyckeln för att läsa kopiorna finns inte på servern, så att den som tar sig in
  där inte kan läsa dem.
- `drift/aterstall <kopia>`: återställer till en tom databas och kontrollerar att
  migreringsversionen och antalet rader stämmer med kopian.
- `drift/README.md`: steg för steg från tom server till ansluten Claude, och hur en
  återställning går till.
- Emil får veta om appen inte svarar eller om den senaste kopian är äldre än två dygn.

## Konton som Emil skapar

Inget av detta görs av appen eller av Claude. Det som är gratis kommer först, så att
inställningarna för inloggningen är kontrollerade innan något beställs.

1. **Auth0**, gratis, med region EU. Välj regionen när tenanten skapas.
2. **En domän**, till exempel en .se-domän, ungefär 290 kr per år.
3. **UpCloud**, ungefär 200 kr per månad med kopior. Beställs när noden är byggd.
4. **Lagring för den extra kopian** på en annan plats i Sverige, till exempel Glesys
   objektlagring, 0,62 kr per GB och månad. Att verifiera: att lagringen ligger i Sverige.
5. **Claude**: en egen anslutning per bolag. Gratisplanen tillåter bara en.

## Utanför

- Fler servrar, automatisk växling vid fel och driftsättning utan Emils godkännande.
- Att ta emot originalfiler (`minne/arendebilagor`).
- Anslutningen till Fortnox (`fortnox/adapter`).

## Öppna frågor

1. Vilken leverantör ska servern ligga hos?
   A) UpCloud i Stockholm (rekommenderas: billigast och dubbelt så mycket minne)
   B) Glesys i Falkenberg (svenskt bolag, ungefär 135 kr dyrare per månad)
2. Hur loggar du in?
   A) lösenordsfritt på Auth0:s gratisnivå (rekommenderas: kostar inget)
   B) lösenord och engångskod, vilket kräver en betald nivå
3. Vilka får nå servern?
   A) bara Anthropics adresser, som Claude ansluter från (rekommenderas: ingen annan kan
      ens försöka; Claude Code på din egen dator når då inte appen)
   B) alla, med inloggningen som skydd
4. Hur mycket arbete får gå förlorat om servern går sönder?
   A) högst ett dygn, med en kopia varje natt (rekommenderas: enkelt, och bokföringen
      finns i Fortnox)
   B) några minuter, med löpande kopiering av databasens logg
5. Hur länge sparas kopiorna?
   A) 30 dagar (rekommenderas: ärenden raderas aldrig i databasen, så kopiorna behöver
      bara skydda mot haverier)
   B) ett år
