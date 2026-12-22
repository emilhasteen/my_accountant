---
name: bygg
description: Byggloopen för my_accountant. Bygger nästa nod i byggrafen med tester först, lägger till nya noder, förfinar specar och visar status. Använd när Emil skriver /bygg eller ber om att bygga, lägga till eller förfina en nod.
argument-hint: "[status | ny <beskrivning> | ny --idé | förfina <nod>|alla | <nod> | --parallel N]"
disable-model-invocation: true
---

# /bygg

Argument: `$ARGUMENTS`

Läs `docs/byggloopen.md` en gång om du inte redan har den i kontexten. Allt du
behöver veta om appen står i filer; chatthistorik räknas inte.

## Välj kommando

| Argument | Gör |
|---|---|
| tomt | bygg nästa nod som är redo (avsnittet Bygg) |
| `<nod>` (finns i `specs/`) | bygg just den noden, om den är klar för bygg |
| `--parallel N` | bygg upp till N oberoende noder samtidigt |
| `status` | kör `python3 tools/bygg.py status` och sammanfatta: vad är redo, vad blockerar, dyraste noderna |
| `ny <beskrivning>` | nytt utkast med frågor, enligt `forfina.md` |
| `ny --idé` + en lista | en `idé`-spec per rad, enligt `forfina.md` |
| `förfina <nod>` / `förfina alla` | idé → utkast → klar för bygg, enligt `forfina.md` |
| annan text | en vag önskan. Bygg den inte: behandla den som `ny <text>` |

Loopen bygger bara noder med status `klar för bygg` vars beroenden är `byggd`.
Ber Emil om att bygga en nod som inte är det: säg vad som saknas och erbjud
`/bygg förfina <nod>`.

## Bygg

### 1. Förbered

```
git fetch origin && git status --short
python3 tools/bygg.py kontrollera
python3 tools/bygg.py reservera [<nod> | --antal N]
```

Huvudcheckouten ska vara ren och på `main`. Skriv ut vilka noder som reserverades.
Ingen nod: visa `python3 tools/bygg.py status` och sluta.

### 2. Starta en byggare per nod

Använd subagenten `byggare` med `isolation: worktree`, en per reserverad nod, alla i
samma meddelande vid `--parallel`. Prompten innehåller bara:

- nodens id och sökvägen till dess `.md` och `.feature`,
- fasen (`tester` första gången),
- vid ett nytt varv: grindtolkens sammanfattning eller granskarens anmärkningar.

Ge aldrig byggaren din egen chatthistorik eller andra noders kontext.

### 3. Fas tester → godkännande

När byggaren kommer tillbaka från fas `tester`:

1. `python3 tools/bygg.py status`: varv och senaste grind för noden.
2. Visa Emil testerna kort: vilka scenarier som binds, vilka invarianter som testas,
   och att de är röda. Fråga med flerval:
   - A) Godkänn testerna (rekommenderas om de täcker varje scenario)
   - B) Ändra: säg vad
   - C) Avbryt noden
3. A: `python3 tools/bygg.py fas <nod> implementation` och starta en ny byggare med
   fas `implementation`. Den får en ny worktree och fortsätter från `bygg/<nod>`. B: ny byggare i fas `tester` med Emils
   ändring. C: `python3 tools/bygg.py slapp <nod>`.

Vid `--parallel`: samla alla noders tester i en fråga, en bokstav per nod.

### 4. Implementation → granskning

När byggaren kommer tillbaka från `implementation` och grinden är grön:

1. `python3 tools/bygg.py fas <nod> granskning`.
2. Starta `granskare` med bara nodens spec, `.feature` och diffen
   (`git fetch origin bygg/<nod> && git diff origin/main...FETCH_HEAD`). Inte
   byggarens resonemang.
3. Godkänd: gå till 5. Anmärkningar: `python3 tools/bygg.py varv <nod>` och starta
   byggaren igen i fas `implementation` med anmärkningarna.

Röd grind: be `grindtolk` sammanfatta grindloggen (byggaren anger sökvägen, i
dess worktree under `.bygg/grind.log`) och ge sammanfattningen till nästa byggare.

### 5. PR

Byggaren har kört `python3 tools/bygg.py byggd <nod>`, committat och pushat
`bygg/<nod>`. Kör `python3 tools/bygg.py fas <nod> byggd` i huvudcheckouten. Öppna PR:en mot `main` med:

- rubrik `bygg: <nod> – <titel>`,
- vilka scenarier som täcks, grindresultat, varv och kostnad,
- avsnittet `## Underkända varv`, om `fas <nod> byggd` skrev ut ett,
- "Föreslagna specändringar" om byggaren hittade något i specen som borde ändras.
  Specen ändras inte i den här PR:en; föreslå `/bygg förfina <nod>` efteråt.

Spara kostnaden: `python3 tools/bygg.py kostnad <nod> --agent byggare --modell sonnet
--tokens-in N --tokens-ut N --usd X` med siffrorna från subagentens resultat, om
de finns. Merge görs av Emil, och merge är det som gör noden byggd.

## Max 3 varv, sedan frågar du

Ett varv kostar: en röd grind när byggaren vill sluta (Stop-hooken räknar) eller
en underkänd granskning (du räknar med `varv`). När noden är i fas `fast`:

- stanna den noden, starta ingen ny byggare för den,
- visa grindtolkens sammanfattning och din bästa gissning om vad i specen som är fel,
- fråga med flerval: A) förfina specen (rekommenderas), B) ett varv till på Opus 5.5,
  C) släpp noden.

Tredje varvet kör byggaren med `model: opus` i Agent-anropet.

## Parallella loopar

- `reservera --antal N` väljer bara noder vars `äger` inte överlappar, och inget
  annat när en nod med `ensam: true` är vald eller körs.
- En worktree, en gren och en PR per nod.
- Börja med en loop tills grindarna och specformatet har satt sig.

## Gör aldrig

- Bygg aldrig en nod som är `idé` eller `utkast`.
- Ändra aldrig specar, regelverk, `CLAUDE.md` eller `.claude/` i ett byggvarv.
- Hoppa aldrig över grinden eller hooks, och inaktivera aldrig ett test.
- Merga aldrig själv.
