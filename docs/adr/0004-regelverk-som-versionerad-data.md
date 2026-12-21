# 0004: Regelverk som versionerad data

Status: accepterad

## Sammanhang

Lagregler och deras parametrar (deadlines, gränsbelopp, momssatser) ändras över
tid och skiljer sig per bolagsform och bokföringsmetod. If-satser utspridda i
koden går inte att granska eller spåra.

## Beslut

- Regelverket ligger i `regelverk/` på svenska, med paragrafhänvisning, och
  versioneras med koden.
- Regelparametrar ligger som data i ett regelpaket med version. Varje
  räkenskapsår pekar på en regelpaketsversion.
- Varje lagregel har minst ett Gherkin-scenario på svenska som citerar paragrafen.
  Det ger spårbarheten lag → scenario → kod.
- Företagsprofilen per tenant är körtidsdata i databasen, aldrig i repot.

## Konsekvenser

- Agenten och testerna läser samma källa.
- En regeländring är en spec-PR som Emil godkänner.
