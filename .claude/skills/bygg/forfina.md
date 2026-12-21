# Nya noder och förfining

Att skriva spec och att bygga hålls isär. Inget i den här filen skriver kod.

## `/bygg ny --idé` + en lista

Emil vill lägga till saker i grafen utan att starta dem.

1. Ta listan efter `--idé`, en idé per rad. Fråga inget.
2. Välj ett område per rad bland mapparna i `specs/` (till exempel `mcp`, `karna`).
   Passar inget: `ideer`.
3. Kör per område: `printf '%s\n' "rad 1" "rad 2" | python3 tools/bygg.py ide --omrade <område>`.
4. `python3 tools/bygg.py kontrollera`.
5. En gren `spec/ideer-<kort-namn>`, en commit, en PR med listan av nya specar.

## `/bygg ny <beskrivning>`

1. **Översätt till ett agentiskt gränssnitt.** Appen har inga knappar. En "knapp"
   blir nästan alltid ett MCP-verktyg eller en API-åtgärd. Skriv utkastet så.
2. **Läs befintliga specar först** (`python3 tools/bygg.py status`, sedan de
   närmaste specarna). Finns en nod som gör nästan samma sak: föreslå en ändring av
   den i stället för en ny nod.
3. **Skriv utkastet** enligt formatet i `specs/README.md`, status `utkast`, med en
   `.feature` och en rubrik `## Öppna frågor`.
4. **Frågerundor** enligt nedan tills checklistan är besvarad.
5. **Klar för bygg** när checklistan är besvarad: ta bort `## Öppna frågor`, sätt
   status `klar för bygg`, kör `python3 tools/bygg.py kontrollera`.
6. **Spec-PR** på grenen `spec/<nod>`. Emil godkänner specen innan någon kod skrivs.

## `/bygg förfina <nod>` och `/bygg förfina alla`

- `idé` → skriv ett utkast ur meningen (steg 1–3 ovan), sedan frågerundor.
- `utkast` → frågerundor på de öppna frågorna.
- `alla`: ta noderna i byggordning (de vars beroenden är närmast byggda först).
  Ställ högst 5 frågor per runda totalt, inte per nod.
- Samla alla ändrade specar i en spec-PR per förfiningspass.

## Checklistan

Varje punkt ska vara besvarad i `## Checklista` innan noden är klar för bygg:

1. Vem använder det (Emil, en agentgraf, CI)?
2. Vad startar det (ett verktygsanrop, ett schema, en händelse)?
3. Vilka bolagsformer (AB, enskild firma)?
4. Vilken bokföringsmetod (kontant, fakturering, båda)?
5. Vilka lagregler gäller, med källa? Osäkert: `Att verifiera:`.
6. Vad är oåterkalleligt, och var ligger godkännandet?
7. Hur testas det: vilka scenarier och vilka invarianter?
8. Vilka filer äger noden? Överlappar de med en annan nod?

## Frågerundor

- En fråga per öppen punkt, som flerval med 2–4 alternativ och ett rekommenderat
  svar med en kort motivering.
- 3 till 5 frågor per runda. Numrera frågorna och bokstavera alternativen.
- Emil svarar med en bokstav per fråga, till exempel `1A 2C 3B`.
- Nästa runda tar bara det som fortfarande är oklart.
- Skriv svaren in i specen som nuläge, inte som en logg över frågorna.

Exempel:

```
1. Var kommer underlagen in?
   A) uppladdning via MCP (rekommenderas: enklast att testa först)
   B) en e-postadress per tenant
   C) Fortnox inkorg
```

## För stort

Ryms specen inte i en nod med en diff på några hundra rader: dela den i barnnoder
med beroenden mellan sig, och fråga Emil om uppdelningen i samma runda.

## Acceptanstester

Gherkin på svenska med `# language: sv` först. Nyckelord: `Egenskap`, `Bakgrund`,
`Scenario`, `Abstrakt Scenario`, `Exempel`, `Givet`, `När`, `Så`, `Och`, `Men`.
Ett scenario som bygger på en lagregel har källan i en kommentar ovanför.
