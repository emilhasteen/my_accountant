# 0014: En server i Sverige med egen Postgres

Status: accepterad
Kompletterar: 0008, 0012

## Sammanhang

Claude når bara en server med en publik adress. Databasen och dess kopior ligger i Sverige
(ADR 0008), och Emil vill att även appen gör det. Den har få användare och få bolag.

## Beslut

- Appen och Postgres körs i var sin container på en enda Linuxserver i Sverige.
- Säkerhetskopiorna är krypterade och ligger på en annan ort i Sverige.
- Leverantören är UpCloud i Stockholm. Reserven är Glesys, om bolaget också ska vara svenskt.
- Inget i koden eller driften känner till leverantören. Allt körs på en tom Linuxserver och
  mot en S3-kompatibel lagring. Ett byte är en ny server och en återställd kopia.
- Databasen ska också gå att flytta till en färdigskött Postgres: Postgres 17, bara vanliga
  tillägg (i dag `pg_trgm`) och ingen superuser för appen eller migreringarna.
- Inloggningen sköts av Auth0 på gratisnivån, med en tenant i EU (ADR 0012). Den får bara
  inloggningsuppgifter, aldrig något ur räkenskaperna.

## Leverantörer

Priser per månad exklusive moms, kontrollerade 2026-12-23. 1 USD är räknad som 10,50 kr.

| | UpCloud | Glesys |
|---|---|---|
| Bolag | finskt | svenskt |
| Server | Stockholm, 2 processorer, 4 GB: ca 150 kr | Falkenberg eller Stockholm, 2 processorer, 2 GB: ca 300 kr |
| Kopior av hela servern | ca 50 kr, i samma datahall | ca 35 kr |
| Krypterade databaskopior på annan ort | Glesys lagring i Falkenberg | Glesys lagring på den andra orten |
| Summa | ca 200 kr | ca 335 kr |

Lagringen för databaskopiorna kostar 0,62 kr per GB. Glesys har den i Falkenberg och
Stockholm. En .se-domän tillkommer med ungefär 290 kr per år.

Källor: upcloud.com/pricing, upcloud.com/global/solutions/starter-plans, glesys.com/pricing,
docs.glesys.com/platform/platform-overview/regional-availability.

## Alternativ som valdes bort

- **Fly.io**, som Emil använder till annat: stänger Stockholm och flyttar allt till
  Frankfurt under början av 2027 (fly.io/changelog/2027-region-consolidation.md).
- **Glesys skötta Postgres**: 725 kr till per månad och ingen root-användare.

## Vad vi vet om Auth0:s gratisnivå

- Den omfattar 25 000 användare och en tenant. Närmaste betalnivå kostar 35 USD per månad.
- Dokumentationen säger inte om CIMD ingår. Reserven är en egen klient hos Auth0 vars id
  skrivs in när anslutningen läggs till i Claude.
- Engångskoder som andra steg ingår inte. Lösenordsfri inloggning ingår.
- En felrapport (anthropics/claude-ai-mcp, ärende 212) beskriver att Claude inte kunde
  ansluta via Auth0. Om felet är löst är okänt.

## Konsekvenser

- Allt som appen sparar ligger i Sverige. Ingen anmälan till Skatteverket om förvaring i
  ett annat EU-land behövs för appens del (BFL 7 kap. 2 och 3 a §§).
- Vi sköter uppdateringar, kopior och återställning själva.
- Går servern sönder är appen nere tills en kopia är återställd. Räkenskaperna finns i
  Fortnox (ADR 0015).
