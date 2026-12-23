# 0014: Drift på Fly.io i Frankfurt med egen Postgres

Status: accepterad
Ersätter: 0008

## Sammanhang

Claude når bara en server med en publik adress. Emil använder redan Fly.io. ADR 0008
krävde en databas i Sverige, eftersom den kunde innehålla räkenskapsinformation. Med ADR
0015 finns all räkenskapsinformation i Fortnox, och databasen är en arbetskopia.

Fly stänger Stockholm. Flytten till Frankfurt börjar i januari 2027 och ska vara klar i
slutet av mars 2027 (fly.io/changelog/2027-region-consolidation.md).

## Beslut

- Appen och en egen Postgres körs i var sin container på Fly.io i Frankfurt (`fra`).
- Databasen nås bara på det privata nätet. Krypterade säkerhetskopior sparas utanför Fly.
- Databasen ska gå att flytta till en färdigskött tjänst, till exempel Neon eller UpCloud:
  - Postgres 17, som båda stöder. Neon har 14 till 19 och UpCloud 15 till 18.
  - Bara tillägg som båda har. I dag används `pg_trgm`.
  - Varken appen eller migreringarna kräver superuser.
- Inloggningen sköts av Auth0 på gratisnivån, med en tenant i EU (ADR 0012).

## Vad som också måste sparas i Sverige

Räkenskapsinformation ska förvaras i Sverige (BFL 7 kap. 2 §). Ett annat EU-land går om
platsen anmäls till Skatteverket, som på begäran ska få omedelbar elektronisk åtkomst, och
om informationen genast går att skriva ut i Sverige (3 a §).

- Allt som är räkenskapsinformation sparas i Fortnox (ADR 0015). Det som finns i Frankfurt
  är kopior och arbetsmaterial.
- **Antagande:** en ren arbetskopia får ligga i Frankfurt utan anmälan. Vi har inte hittat
  något uttalande om det. Stäm av med revisor eller Skatteverket innan riktig bokföring
  hämtas. Håller det inte anmäls platsen enligt 3 a §.
- **Att verifiera:** att Fortnox förvarar uppgifterna i Sverige. Deras sida om säkerhet
  nämner datahallar men inget land.

## Alternativ

Priser per månad exklusive moms, kontrollerade 2026-12-23. 1 USD är räknad som 10,50 kr.

| Alternativ | Pris | Varför inte |
|---|---|---|
| **Fly, egen Postgres: 512 MB till appen, 1 GB till databasen, 10 GB disk** | ca 175 kr | valt |
| Fly Managed Postgres, Developer | 42 kr i stället för databasens ca 120 kr | pausar och vaknar på 15 till 25 sekunder, kopior i ett dygn, högst 5 GB |
| Fly Managed Postgres, Basic | ca 400 kr för databasen | dyrare än det behöver vara nu |
| UpCloud i Stockholm, en server | ca 200 kr | en ny leverantör, och vi sköter hela servern |

Källor: fly.io/pricing.md, docs.fly.io/postgres/developer-plan, upcloud.com/pricing,
neon.com/docs/postgresql/postgres-version-support.

## Vad vi vet om Auth0:s gratisnivå

- Den omfattar 25 000 användare och en tenant. Närmaste betalnivå kostar 35 USD per månad.
- Dokumentationen säger inte om CIMD ingår. Reserven är en egen klient hos Auth0 vars id
  skrivs in när anslutningen läggs till i Claude.
- Engångskoder som andra steg ingår inte. Lösenordsfri inloggning ingår.
- En felrapport (anthropics/claude-ai-mcp, ärende 212) beskriver att Claude inte kunde
  ansluta via Auth0. Om felet är löst är okänt.

## Konsekvenser

- Vi sköter kopior, uppdateringar och återställning av databasen själva.
- Databasen har en enda disk. Går den sönder är appen nere tills en kopia är återställd,
  och det som ändrats efter kopian är borta. Fly tar egna kopior av disken varje dag, men
  de räknas inte som våra säkerhetskopior.
- En flytt till en annan leverantör är ett kort stopp: `pg_dump`, inläsning, ny
  anslutning.
