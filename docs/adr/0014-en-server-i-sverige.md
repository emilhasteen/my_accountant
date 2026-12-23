# 0014: En server i Sverige hos UpCloud, inloggning på Auth0:s gratisnivå

Status: föreslagen

## Sammanhang

Claude når bara en server med en publik adress. Databasen och dess kopior ska ligga i
Sverige (ADR 0008), och inloggningen sköts av en extern tjänst (ADR 0012). Appen har få
användare och få bolag. Leverantörerna är ett förslag tills Emil har godkänt dem.

## Beslut

- Appen och Postgres körs på en enda server hos UpCloud i Stockholm (`se-sto1`).
- En krypterad säkerhetskopia sparas dessutom på en annan plats i Sverige, eftersom
  UpClouds egna kopior ligger i samma datahall som servern.
- Inloggningen sköts av Auth0 på gratisnivån, med en tenant i EU.
- Inget i koden är knutet till leverantörerna. Ett byte är en ny server och en ny
  konfiguration.

## Jämförelse av drift

Priser per månad exklusive moms, kontrollerade 2026-12-23. 1 USD är räknad som 10,50 kr.

| Alternativ | Pris | För | Emot |
|---|---|---|---|
| UpCloud, Stockholm, 2 processorer, 4 GB | ca 150 kr, ca 200 kr med kopior | billigast för minnet | finskt bolag, kopiorna i samma datahall |
| Glesys, Falkenberg, 2 processorer, 2 GB | ca 300 kr, ca 335 kr med kopior | svenskt bolag | dyrare, mindre minne |
| Glesys skötta Postgres, utöver servern | 725 kr till | leverantören sköter databasen | dyrt, ingen root-användare, och migreringen skapar roller |

En .se-domän tillkommer med ungefär 290 kr per år. Källor: upcloud.com/pricing,
upcloud.com/global/solutions/starter-plans, glesys.com/pricing,
upcloud.com/docs/products/block-storage/backups.

## Vad vi vet om Auth0:s gratisnivå

- Den omfattar 25 000 användare och en tenant (auth0.com/pricing). Närmaste betalnivå
  kostar 35 USD per månad.
- Tokens per adress ingår enligt ett svar i Auth0:s forum, inte enligt dokumentationen.
- Dokumentationen säger inte om CIMD ingår. Reserven är en egen klient hos Auth0 vars id
  skrivs in när anslutningen läggs till i Claude.
- Engångskoder som andra steg ingår inte. Lösenordsfri inloggning ingår.
- En felrapport (anthropics/claude-ai-mcp, ärende 212) beskriver att Claude inte kunde
  ansluta via Auth0. Om felet är löst är okänt.

## Konsekvenser

- Vi sköter uppdateringar, övervakning och återställning själva.
- Går servern sönder är appen nere tills den är återställd. Bokföringen finns i Fortnox,
  men ärenden och anteckningar finns bara i databasen och dess kopior.
- Innan servern beställs kontrolleras i ett gratis Auth0-konto att CIMD och tokens per
  adress går att slå på. Hela inloggningen från Claude går att prova först när servern är
  igång. UpCloud debiterar per timme, så ett misslyckat försök kostar lite. Fungerar det
  inte väljs en annan tjänst i en ny ADR.
