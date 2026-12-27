---
id: drift/server
titel: Appen körs på en server i Sverige som Claude når
status: byggd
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
- Startar: ett kommando på servern. Säkerhetskopian och kontrollen går på schema.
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

- `drift/compose.yaml`: tre containrar på en Linuxserver med Ubuntu. En webbserver med
  automatiskt certifikat, appen (`my_accountant.mcp.server:create`) och Postgres 17. Bara
  webbservern nås utifrån, på port 443 och på port 80 för certifikatet.
- Allt som skiljer leverantörerna åt är inställningar: appens adress och en S3-kompatibel
  lagring. Ingen fil i `drift/` nämner en leverantör, utom `drift/README.md`.
- `drift/exempel.env` visar varje inställning. Den riktiga filen ligger på servern och kan
  bara läsas av dess administratör. Hemligheter ligger aldrig i repot, som är publikt, och
  aldrig i loggen.
- Appen loggar in i databasen med en användare som bara har rollen `app`. Migreringar
  körs av databasens ägare, som inte är superuser.
- `drift/installera`: gör en tom server med Ubuntu redo: Docker, inställningar med nya
  lösenord och appens image. Startar inget, så att en kopia kan återställas först.
- `drift/uppdatera`: bygger den nya versionen, migrerar och byter sedan. Misslyckas
  bygget eller migreringen fortsätter den gamla versionen. Samma kommando används första
  gången.
- `python -m my_accountant.admin <namn>` lägger till ett bolag och skriver ut dess id och
  adress. Roller ges med kommandot som redan finns, `python -m my_accountant.api.members`,
  och användarens id är det som Claude visar i felet `NOT_A_MEMBER`. `drift/admin` kör
  båda på servern. Emil kör dem, aldrig en LLM.
- `drift/kopiera`: en krypterad `pg_dump` till lagringen på en annan ort i Sverige, varje
  natt. Servern har bara nyckeln för att kryptera. När en ny kopia är sparad tas kopior
  äldre än 30 dagar bort, aldrig annars.
- `drift/aterstall`: läser en dekrypterad kopia och återställer den till en tom databas,
  antingen allt eller inget. Skriver ut migreringsversionen och antalet rader per tabell.
  Nyckeln för att läsa kopian behöver aldrig finnas på servern. Samma kommando används för
  att byta leverantör.
- `drift/kontrollera`: ser till att appen svarar på sin publika adress och att databasen
  är igång, var femte minut.
- Lyckas kontrollen eller kopian skickas en signal till en övervakningstjänst, som
  meddelar Emil när signalen uteblir. Signalen innehåller inga uppgifter.
- `drift/README.md`: steg för steg från tom server till ansluten Claude, och hur en
  återställning, ett byte av nyckel och ett byte av leverantör går till.

## Konton som Emil skapar

Det som är gratis kommer först, så att inställningarna för inloggningen är kontrollerade
innan något beställs.

1. **Auth0**, gratis, med region EU och lösenordsfri inloggning. Regionen väljs när
   tenanten skapas.
2. **En övervakningstjänst** som larmar när en signal uteblir, till exempel
   healthchecks.io.
3. **Glesys**, för lagringen av databaskopiorna i Falkenberg.
4. **UpCloud** i Stockholm, en server med Ubuntu och 4 GB minne, ungefär 200 kr per månad.
5. **En underdomän** till en domän som Emil redan har: en enda ny DNS-post som pekar på
   servern. Domänens övriga poster används av annat och rörs aldrig.
6. **Claude**: en egen anslutning per bolag. Gratisplanen tillåter bara en.

## Utanför

- Fler servrar, automatisk växling vid fel och uppdatering utan Emils ja.
- Att bifoga underlag i Fortnox (`fortnox/underlag`).
- Anslutningen till Fortnox (`fortnox/adapter`).
