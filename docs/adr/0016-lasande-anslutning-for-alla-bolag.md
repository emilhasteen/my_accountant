# 0016: En läsande anslutning för alla bolags kalendrar

Status: föreslagen
Kompletterar: 0012

## Sammanhang

Enligt [ADR 0012](0012-extern-inloggning.md) har varje bolag en egen adress, och en token
gäller ett bolag. Emil vill se kommande frister för alla bolag i en lista. En anslutning
som når allt i alla bolag skulle göra det lätt att blanda ihop dem.

## Beslut

- En särskild adress, `/alla-bolag/mcp`, visar kalendern för de bolag där användaren har
  en roll. Den har en egen mottagare i token och kan inte användas på ett bolags adress.
- Den kan bara läsa, och bara bolagets namn och dess frister med status.
- Varje bolag läses för sig i en egen `tenant_session`. Policyn per tenant i
  [ADR 0003](0003-postgres-rls-per-tenant.md) gäller oförändrad. Enda undantaget är att en
  användare kan läsa sina egna rader i `members`.
- Allt som ändrar något görs i bolagets egen anslutning.

## Konsekvenser

- En anslutning till i Claude, och en adress till hos inloggningstjänsten.
- Fler uppgifter över flera bolag kräver ett nytt beslut.
