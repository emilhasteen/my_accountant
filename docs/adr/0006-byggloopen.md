# 0006: Byggloopen

Status: accepterad

## Sammanhang

Appen byggs av Claude Code i en loop. Loopen behöver ett minne som inte glider isär
från koden, grindar som agenten inte kan kringgå och en kostnad som går att mäta.

## Beslut

- Byggrafen är headrarna i `specs/**/*.md`. Git är sanningen. Ingen grafdatabas.
- Status: `idé` → `utkast` → `klar för bygg` → `byggd`. Bara `klar för bygg` byggs.
  Merge gör en nod byggd. Att en nod körs står i körningstillståndet, inte i specen.
- Tester först. Hooks låser testerna efter godkännandet och låser specar och
  regelverk under hela byggvarvet.
- En Stop-hook kör `make gate` och blockerar avslut medan något är rött, högst 3 varv.
- Körningstillståndet ligger i `.bygg/körning.db` (SQLite, git-ignorerad) och kan raderas.
- Parallella loopar bara för noder utan överlappande `äger`, i egna worktrees.
  `ensam: true` körs utan sällskap.
- Byggverktygen (`tools/`) använder bara Pythons standardbibliotek, så att hooks
  fungerar innan beroenden är installerade, även med macOS systempython (3.9).
- Att skriva spec och att bygga hålls isär, men båda nås via `/bygg`
  (`ny`, `förfina`) så att det finns ett kommando att minnas.
- Skill-namn utan å, ä, ö (`/stada`, inte `/städa`) för att undvika problem i
  kommandoraden.

## Konsekvenser

- Specformatet och grindarna är svåra att byta när många noder finns. Börja med en loop.
- Detaljerna står i [docs/byggloopen.md](../byggloopen.md).
