# 0012: Inloggning via en extern OAuth-tjänst

Status: accepterad

## Sammanhang

Claude ansluter till appen som en egen anslutning och loggar in användaren med OAuth.
Claudes anslutningar kräver att servern svarar 401 med en pekare till sin metadata, att
inloggningstjänsten har PKCE (S256), och att Claude kan identifiera sig med Client ID
Metadata Documents (CIMD) eller registrera sig själv (DCR). MCP-specen 2026-07-28 kräver
att servern bara godtar tokens som är utfärdade för just den, och avråder från DCR.
Källor: claude.com/docs/connectors/building/authentication och
modelcontextprotocol.io/specification/2026-07-28/basic/authorization.

## Beslut

- En extern tjänst sköter konton, lösenord och tvåstegsinloggning. Appen tar bara emot
  och kontrollerar tokens (JWT) och har inga egna lösenord eller API-nycklar.
- Koden är inte knuten till en leverantör. Utfärdare och nyckeladress är konfiguration.
- Varje bolag har en egen adress och en egen anslutning i Claude. En token gäller ett
  bolag. Emil arbetar med ett bolag per chatt. Det finns inget "aktivt bolag" som två chattar kan dela och blanda ihop.
- Roller ligger i vår databas, inte hos leverantören.
- Leverantören ska ha CIMD, PKCE, tokens med mottagare per adress och lagring i EU.
  Förstahandsval: Auth0 med en tenant i EU.

## Jämförelse

| Tjänst | För | Emot |
|---|---|---|
| Auth0 | CIMD, EU-region, gratisnivå | varje bolags adress läggs in för hand |
| WorkOS AuthKit | CIMD, mottagare per adress, gratis för få användare | tjänsten är USA-baserad |
| Keycloak (egen drift) | allt i Sverige, ingen leverantör | CIMD och mottagare per adress är experimentella, egen drift |

## Konsekvenser

- Bara inloggningsuppgifter (e-post, lösenord) lagras hos tjänsten. Bokföringen och
  ärendena når den aldrig, så kravet på förvaring i Sverige (ADR 0008) berörs inte.
- Ligger tjänsten nere kan ingen logga in, men en giltig token fungerar tills den går ut.
- Ett nytt bolag kräver en ny adress hos tjänsten och en ny anslutning i Claude.
- Att verifiera innan ett konto skapas: att Auth0:s gratisnivå räcker för CIMD och
  tokens per adress med Claude. Annars väljs en annan tjänst utan att koden ändras.
