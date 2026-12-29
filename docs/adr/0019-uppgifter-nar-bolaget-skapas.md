# 0019: Uppgifterna läggs in när bolaget skapas, personnummer aldrig via Claude

Status: accepterad
Kompletterar: 0017

## Sammanhang

[ADR 0017](0017-nya-bolag-skapas-fran-alla-bolag.md) säger att ett nytt bolags uppgifter
läggs in i dess egen anslutning. Då måste Emil lägga till en anslutning, logga in och byta
chatt mitt i uppläggningen. En enskild firmas organisationsnummer är dessutom ett
personnummer, och Claude tar inte emot sådana. Det stoppade hela profilen.

## Beslut

- "Alla bolag" får ta emot uppgifterna om ett bolag i samma steg som bolaget skapas.
  Uppgifterna i ett bolag som redan finns nås fortfarande bara i dess egen anslutning.
- Bolaget och uppgifterna sparas i samma transaktion, efter att Emil har sett dem alla.
- Organisationsnumret krävs inte för att spara uppgifterna. Den som behöver det säger att
  det saknas.
- En enskild firmas nummer skrivs in av Emil på servern. Det tas aldrig emot av ett
  verktyg och visas aldrig i ett svar.
- Ett värde får följa av lag eller av ett annat svar bara om skälet visas före godkännandet.

## Konsekvenser

- Kalendern fungerar innan bolaget har en egen anslutning.
- En blankett för en enskild firma saknar numret tills det är inlagt på servern.
