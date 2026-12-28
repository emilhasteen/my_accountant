# 0016: En anslutning för alla bolags kalendrar

Status: accepterad
Kompletterar: 0012

## Sammanhang

Enligt [ADR 0012](0012-extern-inloggning.md) har varje bolag en egen adress, och en token
gäller ett bolag. Emil vill se kommande frister för alla bolag i en lista. En anslutning
som når allt i alla bolag skulle göra det lätt att blanda ihop dem. Han vill också kunna
arbeta med ett bolags bokföring och se alla bolags kalendrar i samma chatt.

## Beslut

- En särskild adress, `/alla-bolag/mcp`, visar kalendern för de bolag där användaren har
  en roll. Den har en egen mottagare i token och kan inte användas på ett bolags adress.
- Den visar bara bolagets namn och dess aktiviteter med status. Det enda den kan ändra är
  att klarmarkera en aktivitet och ångra det. Det bokför och lämnar ingenting.
- Vilket bolag en klarmarkering gäller avgörs av raden, inte av en parameter för bolag.
  Raden söks bara bland bolag där användaren har en roll, och rollen prövas per bolag.
- Anslutningen kan vara på samtidigt som ett bolags egen anslutning. Regeln att en chatt
  gäller ett bolag står kvar för bokföring och ärenden.
- Varje bolag läses för sig i en egen `tenant_session`. Policyn per tenant i
  [ADR 0003](0003-postgres-rls-per-tenant.md) gäller oförändrad. Enda undantaget är att en
  användare kan läsa sina egna rader i `members`.
- Allt annat som ändrar något görs i bolagets egen anslutning.

## Konsekvenser

- En anslutning till i Claude, och en adress till hos inloggningstjänsten.
- Fler uppgifter över flera bolag kräver ett nytt beslut.
