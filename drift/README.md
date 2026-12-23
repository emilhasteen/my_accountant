# Drift: från tom server till ansluten Claude

Appen körs i tre containrar på en server: webbservern, appen och databasen. Besluten står
i ADR 0008, 0012 och 0014. Gör stegen i ordning. Allt som är hemligt sparar du i din
lösenordshanterare, aldrig i repot.

## 1. Inloggningen (Auth0, gratis)

1. Skapa en tenant och välj **regionen EU**. Regionen går inte att byta efteråt.
2. Settings > Advanced > Settings: slå på **Client ID Metadata Document Registration**,
   **Resource Parameter Compatibility Profile** och **Include Issuer in Authorization
   Responses**.
3. Authentication > Authentication Profile: välj **Identifier First**.
4. Authentication > Passwordless > Email: slå på engångskod. Öppna anslutningens
   inställningar och slå på **Promote Connection to Domain Level** under Advanced.
5. Authentication > Database och Social: stäng av de anslutningar som redan finns, så att
   e-post är det enda sättet att logga in.
6. Applications > Applications > Create Application > **Import from URL**: klistra in
   `https://claude.ai/oauth/mcp-oauth-client-metadata` och kontrollera att återadressen är
   `https://claude.ai/api/mcp/auth_callback`. Låt **Dynamic CIMD Registration** vara av, så
   att inget annat program än Claude kan ansluta.

`AUTH_ISSUER` är `https://<tenantens domän>/` med avslutande snedstreck. `AUTH_JWKS_URL` är
samma adress följd av `.well-known/jwks.json`.

## 2. Övervakningen (till exempel healthchecks.io, gratis)

Skapa två kontroller och låt dem larma till din e-post:

| Inställning | Period | Respit |
|---|---|---|
| `SIGNAL_APP` | 5 minuter | 10 minuter |
| `SIGNAL_KOPIA` | 1 dygn | 3 timmar |

## 3. Lagringen (Glesys, Falkenberg)

Object storage > Create, med datacenter Falkenberg och en bucket. Den hemliga nyckeln visas
bara en gång. `S3_ENDPOINT` är `https://objects.dc-fbg1.glesys.net` och `S3_REGION` är
`dc-fbg1`.

## 4. Nyckeln till säkerhetskopiorna

På din egen dator, med programmet [age](https://github.com/FiloSottile/age):

```
age-keygen -o bok-nyckel.txt
```

Raden som börjar med `age1` är `KOPIA_PUBLIK_NYCKEL`. Filen är den privata nyckeln. Spara
den på två ställen, till exempel i lösenordshanteraren och utskriven. **Utan den går ingen
kopia att läsa.** Lägg den aldrig på servern.

## 5. Servern (UpCloud, Stockholm)

1. Skapa en server med Ubuntu 24.04 och 4 GB minne. Logga in med SSH-nyckel, inte lösenord.
2. Öppna bara portarna 22, 80 och 443 i **leverantörens** brandvägg. Docker går förbi `ufw`.
3. Lägg till **en ny** A-post för underdomänen, som pekar på serverns IPv4-adress. Rör inte
   domänens övriga poster.
4. Installera Docker från [Dockers egen källa](https://docs.docker.com/engine/install/ubuntu/)
   och slå på automatiska säkerhetsuppdateringar: `dpkg-reconfigure -plow unattended-upgrades`.
5. Hämta appen och fyll i inställningarna:

```
git clone https://github.com/emilhasteen/my_accountant /opt/bok
cd /opt/bok/drift
cp exempel.env .env && chmod 600 .env && nano .env
./uppdatera
```

Spara en kopia av `.env` i lösenordshanteraren. Den behövs om servern går förlorad.

Certifikatet hämtas av sig självt när DNS-posten har slagit igenom. Slå sedan på schemat
och se att båda kontrollerna hos övervakningen blir gröna:

```
cp schema.cron /etc/cron.d/bok
./kontrollera && ./kopiera
```

Prova en återställning innan du litar på kopiorna, se nedan.

## 6. Ett bolag

1. På servern: `./admin bolag "Bolagets namn"`. Det skriver ut bolagets id och adress.
2. I Auth0, Applications > APIs > Create API: **Identifier** ska vara exakt adressen,
   tecken för tecken, och signeringen RS256. Under Settings > Default Permissions for
   Third-Party Applications: sätt User-Delegated Access till **All**.
3. I Claude: Inställningar > Connectors > lägg till en egen anslutning med samma adress.
   Logga in med din e-post och koden du får.
4. Be Claude använda verktyget `vilket_bolag`. Första gången svarar det `NOT_A_MEMBER` och
   visar ditt användar-id. Ge det en roll på servern:

```
./admin roll add --tenant <bolagets id> --subject '<användar-id>' --role ansvarig
```

5. Fråga igen. Nu ska bolagets namn visas. Stäng sedan av nya registreringar i Auth0, på
   e-postanslutningen: **Disable Sign Ups**. En främling som loggar in ser ändå ingenting,
   eftersom rollen saknas.

Varje bolag får en egen anslutning, och en chatt gäller ett bolag.

Går inloggningen inte att slutföra: titta i Auth0 under Monitoring > Logs. Hittar Claude
inte rätt klient kan du skapa en vanlig applikation i Auth0 med återadressen
`https://claude.ai/api/mcp/auth_callback` och ange dess Client ID i anslutningens
avancerade inställningar i Claude.

## Uppdatera

```
cd /opt/bok && drift/kopiera && git pull && drift/uppdatera
```

Misslyckas bygget eller migreringen fortsätter den gamla versionen. Kör det också en gång
i månaden utan nya ändringar, så hämtas säkerhetsrättningar till databasen och webbservern.

## Återställ

Databasen måste vara tom. Skriptet vägrar annars. På en ny server:

1. Gör steg 5 med samma `.env`, men stanna före `./uppdatera`. Lägg inte till någon
   DNS-post: ändra den som finns så att den pekar på den nya servern.
2. Hämta och återställ kopian från din egen dator:

```
ssh root@<server> /opt/bok/drift/hamta
ssh root@<server> /opt/bok/drift/hamta <namn> > kopia.age
age -d -i bok-nyckel.txt kopia.age | ssh root@<server> /opt/bok/drift/aterstall
ssh root@<server> /opt/bok/drift/uppdatera
```

3. Jämför antalet rader som skrivs ut med vad du väntar dig, och öppna ett ärende i Claude.
4. Slå på schemat och kör `./kontrollera && ./kopiera`, som sist i steg 5.

**Prova utan att röra databasen i drift:** kör samma `aterstall` på en annan dator med
Docker och en kopia av `.env`, och ta bort allt efteråt med `docker compose down -v`.
Det kommandot raderar databasen. **Kör det aldrig på servern.**

## Byt nyckel eller lösenord

- **Säkerhetskopiorna:** skapa en ny nyckel som i steg 4, byt `KOPIA_PUBLIK_NYCKEL` och kör
  `./kopiera`. Behåll den gamla privata nyckeln i 30 dagar, för de äldre kopiorna.
- **Lagringen:** skapa en ny nyckel hos leverantören, byt i `.env`, kör `./kopiera` och ta
  sedan bort den gamla.
- **Databasen:** kör `docker compose exec db psql -U postgres -d bok` och där
  `\password app_login` (eller `owner`, `postgres`). Byt samma värde i `.env` och kör
  `docker compose up -d`.

## Byt leverantör

1. Beställ den nya servern, men rör inte DNS-posten än.
2. På den gamla servern: `docker compose stop app webb`, ta bort `/etc/cron.d/bok` och kör
   `./kopiera`. Ingen kan skriva något under tiden.
3. Återställ kopian på den nya servern, enligt avsnittet ovan. DNS-posten pekas om där.
   Bolagens adresser är desamma, så Claude och Auth0 rörs inte.
4. Ta bort den gamla servern först när allt fungerar.

En annan lagring byts genom inställningarna som börjar med `S3_`.
