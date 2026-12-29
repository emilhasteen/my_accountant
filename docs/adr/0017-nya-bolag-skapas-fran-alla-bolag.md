# 0017: Nya bolag skapas från anslutningen "Alla bolag"

Status: accepterad
Kompletterar: 0016

## Sammanhang

Ett bolags anslutning gäller ett bolag som redan finns, så ett verktyg som skapar bolag
hör inte hemma där. [ADR 0016](0016-anslutning-for-alla-bolags-kalendrar.md) säger att
"Alla bolag" bara kan klarmarkera, och att allt annat görs i bolagets egen anslutning.
En egen anslutning för att skapa bolag skulle bli en till att hålla reda på.

## Beslut

- "Alla bolag" får också skapa ett nytt, tomt bolag. Det är ett undantag från ADR 0016,
  som i övrigt gäller oförändrad: i de bolag som finns når den bara kalendern.
- Bara den som är utpekad i serverns inställningar får skapa bolag. En roll i ett bolag
  räcker inte.
- Den som skapar bolaget blir dess ansvariga. Ingen kan få en roll i ett befintligt bolag
  den här vägen.
- Appen lägger själv in bolagets adress hos inloggningstjänsten, med en nyckel som bara
  finns på servern. Anslutningen i Claude läggs till för hand.
- Bolagets uppgifter läggs in i bolagets egen anslutning.

## Konsekvenser

- Den som får tag i nyckeln kan troligen styra hela inloggningen. Den som tar sig in på
  servern når redan databasen, så risken bedöms som godtagbar.
- Ett nytt bolag syns direkt i "Alla bolag", under det som saknar uppgifter.
- Att byta namn på eller ta bort bolag kräver ett nytt beslut.
