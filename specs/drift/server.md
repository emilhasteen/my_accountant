---
id: drift/server
titel: Appen körs på Fly.io så att Claude når den
status: utkast
beroenden: [mcp/server, mcp/arenden]
äger:
  - drift/**
  - src/my_accountant/admin.py
  - tests/drift/**
kontext: [docs/arkitektur.md, docs/adr/0012-extern-inloggning.md, docs/adr/0014-fly-i-frankfurt.md, docs/adr/0015-appen-ar-aldrig-master.md]
ensam: false
---

# Drift

## Mål

Appen körs på Fly.io i Frankfurt med en publik adress, så att Emil kan ansluta Claude till
sina bolag. Går databasen sönder går den att återställa så som den var när den senaste
säkerhetskopian togs.

## Checklista

- Vem: Emil, som startar och uppdaterar. Claude ansluter.
- Startar: ett kommando från Emils dator. Säkerhetskopian går på schema varje natt.
- Bolagsformer: AB och enskild firma, samma beteende.
- Bokföringsmetod: berörs inte.
- Lagregler: databasen är en arbetskopia och räkenskaperna finns i Fortnox (ADR 0015). Vad
  som måste förvaras i Sverige, och antagandet att stämma av, står i ADR 0014.
- Oåterkalleligt: att återställa en kopia över en databas i drift och att radera kopior.
  Återställningen vägrar om databasen inte är tom. Varje ändring i produktion kräver Emils
  godkännande.
- Test: scenarierna körs mot samma containrar som i drift, utan ett konto hos Fly.

## Gränssnitt

- Två containrar i `fra`: appen (`my_accountant.mcp.server:create`) och Postgres 17 med en
  disk. Fly sköter certifikatet. Databasen har ingen publik adress.
- Appen loggar in i databasen med en användare som bara har rollen `app`. Migreringar
  körs av en egen användare utan superuser, innan den nya versionen tar över. Misslyckas de
  fortsätter den gamla versionen.
- Hemligheter ligger i Flys hemligheter, aldrig i repot, som är publikt, och aldrig i loggen.
- `python -m my_accountant.admin bolag <namn>` lägger till ett bolag och skriver ut dess
  adress. `... medlem <bolag> <användar-id> <roll>` ger en användare en roll. Id:t är det
  som Claude visar i felet `NOT_A_MEMBER`. Kommandona körs av Emil, aldrig av en LLM.
- `drift/kopiera`: en krypterad `pg_dump` varje natt till en lagring utanför Fly. Nyckeln
  för att läsa kopiorna finns inte hos Fly.
- `drift/aterstall <kopia>`: återställer till en tom databas, skapar om databasens
  användare och kontrollerar att migreringsversionen och antalet rader stämmer. Samma
  kommando används för att flytta till en annan leverantör.
- `drift/README.md`: steg för steg från inget till ansluten Claude, och hur en
  återställning och en flytt går till.
- Emil får veta om appen inte svarar eller om den senaste kopian är äldre än två dygn.

## Konton som Emil skapar

1. **Auth0**, gratis, med region EU. Regionen väljs när tenanten skapas.
2. **Fly.io**: Emil har redan ett konto. Appen får en egen organisation, så att den hålls
   isär från annat. Ungefär 175 kr per månad.
3. **Lagring för säkerhetskopiorna** utanför Fly, uppskattningsvis några kronor per månad.
4. **Claude**: en egen anslutning per bolag. Gratisplanen tillåter bara en.

## Utanför

- Fler exemplar av databasen, automatisk växling vid fel och uppdatering utan Emils ja.
- Att bifoga underlag i Fortnox (`fortnox/underlag`).
- Anslutningen till Fortnox (`fortnox/adapter`).

## Öppna frågor

1. Vilken adress ska appen ha?
   A) Flys egen, `<namn>.fly.dev` (rekommenderas nu: gratis och direkt klar; ett byte
      senare betyder att varje bolag ansluts på nytt i Claude)
   B) en egen domän från början, ungefär 290 kr per år
2. Var ska säkerhetskopiorna ligga?
   A) objektlagring i Sverige, till exempel Glesys (rekommenderas: en annan leverantör
      och ett annat land än databasen)
   B) en lagring du redan använder
3. Hur loggar du in?
   A) lösenordsfritt på Auth0:s gratisnivå (rekommenderas: kostar inget)
   B) lösenord och engångskod, vilket kräver en betald nivå
4. Hur mycket arbete får gå förlorat om databasen går sönder?
   A) högst ett dygn, med en kopia varje natt (rekommenderas: räkenskaperna finns i Fortnox)
   B) några minuter, med löpande kopiering av databasens logg
5. Hur länge sparas kopiorna?
   A) 30 dagar (rekommenderas: de skyddar mot haverier och är inget arkiv)
   B) ett år
