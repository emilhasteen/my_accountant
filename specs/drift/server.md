---
id: drift/server
titel: Appen körs på en server i Sverige som Claude når
status: utkast
beroenden: [mcp/server, mcp/arenden]
äger:
  - drift/**
  - src/my_accountant/admin.py
  - tests/drift/**
kontext: [docs/arkitektur.md, docs/adr/0008-egen-postgres-i-sverige.md, docs/adr/0012-extern-inloggning.md, docs/adr/0014-en-server-i-sverige.md, docs/adr/0015-appen-ar-aldrig-master.md]
ensam: false
---

# Drift

## Mål

Appen körs på en server i Sverige med en publik adress, så att Emil kan ansluta Claude till
sina bolag. Går servern sönder går databasen att återställa så som den var när den senaste
säkerhetskopian togs. Leverantören går att byta utan att ändra något i `drift/`.

## Checklista

- Vem: Emil, som startar och uppdaterar. Claude ansluter.
- Startar: ett kommando på servern. Säkerhetskopian går på schema varje natt.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: berörs inte.
- Lagregler: räkenskaperna finns i Fortnox (ADR 0015). Appens databas och dess kopior
  ligger ändå i Sverige, eftersom de kan innehålla räkenskapsinformation (BFL 7 kap. 2 §,
  ADR 0008).
- Oåterkalleligt: att återställa en kopia över en databas i drift och att radera kopior.
  Återställningen vägrar om databasen inte är tom. Varje ändring i produktion kräver Emils
  godkännande.
- Test: scenarierna körs mot samma containrar som i drift, utan ett konto hos leverantören.

## Gränssnitt

- `drift/compose.yaml`: tre containrar på en tom Linuxserver. En webbserver med automatiskt
  certifikat, appen (`my_accountant.mcp.server:create`) och Postgres 17. Bara webbservern
  nås utifrån, på port 443 och på port 80 för certifikatet.
- Allt som skiljer leverantörerna åt är inställningar: serverns adress samt adress, namn
  och nycklar för en S3-kompatibel lagring. Ingen fil i `drift/` nämner en leverantör,
  utom beställningsstegen i `drift/README.md`.
- Appen loggar in i databasen med en användare som bara har rollen `app`. Migreringar
  körs av en egen användare utan superuser, innan den nya versionen tar över. Misslyckas de
  fortsätter den gamla versionen.
- Hemligheter ligger i en fil på servern som bara dess administratör kan läsa. De ligger
  aldrig i repot, som är publikt, och aldrig i loggen.
- `python -m my_accountant.admin bolag <namn>` lägger till ett bolag och skriver ut dess
  adress. `... medlem <bolag> <användar-id> <roll>` ger en användare en roll. Id:t är det
  som Claude visar i felet `NOT_A_MEMBER`. Kommandona körs av Emil, aldrig av en LLM.
- `drift/kopiera`: en krypterad `pg_dump` varje natt till lagringen på en annan ort i
  Sverige. Nyckeln för att läsa kopiorna finns inte på servern.
- `drift/aterstall <kopia>`: återställer till en tom databas, skapar om databasens
  användare och kontrollerar att migreringsversionen och antalet rader stämmer. Samma
  kommando används för att byta leverantör.
- `drift/README.md`: steg för steg från tom server till ansluten Claude, och hur en
  återställning och ett byte av leverantör går till.
- Emil får veta om appen inte svarar eller om den senaste kopian är äldre än två dygn.

## Konton som Emil skapar

Det som är gratis kommer först, så att inställningarna för inloggningen är kontrollerade
innan något beställs.

1. **Auth0**, gratis, med region EU. Regionen väljs när tenanten skapas.
2. **En domän**, till exempel en .se-domän, ungefär 290 kr per år.
3. **Glesys**, för lagringen av databaskopiorna i Falkenberg, någon krona per månad.
4. **UpCloud** i Stockholm, ungefär 200 kr per månad. Beställs när noden är byggd. Blir
   valet Glesys även för servern behövs inte det här kontot.
5. **Claude**: en egen anslutning per bolag. Gratisplanen tillåter bara en.

## Utanför

- Fler servrar, automatisk växling vid fel och uppdatering utan Emils ja.
- Att bifoga underlag i Fortnox (`fortnox/underlag`).
- Anslutningen till Fortnox (`fortnox/adapter`).

## Öppna frågor

1. Vilken leverantör ska servern ligga hos?
   A) UpCloud i Stockholm (rekommenderas: ungefär 135 kr billigare per månad och dubbelt
      så mycket minne, men bolaget är finskt)
   B) Glesys (svenskt bolag)
2. Vilken domän ska appen ha?
   A) en ny .se-domän
   B) en underdomän till en domän du redan har (rekommenderas om du har en: kostar inget)
3. Hur loggar du in?
   A) lösenordsfritt på Auth0:s gratisnivå (rekommenderas: kostar inget)
   B) lösenord och engångskod, vilket kräver en betald nivå
4. Hur mycket arbete får gå förlorat om servern går sönder?
   A) högst ett dygn, med en kopia varje natt (rekommenderas: räkenskaperna finns i Fortnox)
   B) några minuter, med löpande kopiering av databasens logg
5. Hur länge sparas kopiorna?
   A) 30 dagar (rekommenderas: de skyddar mot haverier och är inget arkiv)
   B) ett år
