# my_accountant

Agentisk bokföringsapp för svenska bolag (AB och enskild firma). LLM:en föreslår,
den deterministiska kärnan avgör. Fortnox är master, databasen är en kopia.

Den här filen är ett index. Läs bara de filer som din uppgift behöver.

## Språk

- Kontext, specar, ADR:er, regelverk och commit-meddelanden: svenska.
- Kod, identifierare, docstrings och kodkommentarer: engelska.
- Domäntermer översätts enligt [docs/ordlista.md](docs/ordlista.md). Hitta inte på egna.

## Var finns vad

| Behöver du | Läs |
|---|---|
| Hur systemet hänger ihop | [docs/arkitektur.md](docs/arkitektur.md) |
| Hur appen byggs (/bygg, grindar) | [docs/byggloopen.md](docs/byggloopen.md) |
| Hur kvalitet verifieras | [docs/verifiering.md](docs/verifiering.md) |
| Giltiga arkitekturbeslut | [docs/adr/README.md](docs/adr/README.md) |
| Lagregler med paragrafhänvisning | [regelverk/README.md](regelverk/README.md) |
| Byggnoder: mål, beroenden, acceptans | [specs/README.md](specs/README.md) |
| Svenska termer och deras namn i koden | [docs/ordlista.md](docs/ordlista.md) |

## Regler som alltid gäller

1. **Står det inte i en fil finns det inte.** Chatthistorik och tidigare körningar
   räknas inte. Bestående lärdomar skrivs i en spec eller en ny ADR i samma PR.
2. **Specen först, sedan testerna, sedan koden.** Bara noder med status
   `klar för bygg` byggs. Vaga önskemål blir först ett utkast (`/bygg ny`).
3. **Kärnan är domaren.** Ingen LLM räknar moms, saldon eller balans. Det gör kod.
4. **Pengar är heltal i öre** (eller `Decimal`), aldrig `float`.
5. **Fortnox är master.** Databasen är en kopia som bara hämtningen skriver.
   **Appen läser bara från Fortnox.** Skriv aldrig kod som kan ändra något där. Nya
   verifikationer blir en SIE-fil, som Emil själv läser in, och konteringen visas i
   chatten (ADR 0018, 0020).
   Inget i appen är master för räkenskaperna (ADR 0015). Rättelse sker med en ny
   verifikation (BFL 5 kap. 5 §).
6. **Servern avgör tenant**, ur adressen eller bolagskoden (ADR 0021). En LLM fyller aldrig
   i ett tenant-id, och ett bolags namn bara när chatten väljer bolag.
7. **Steg som blir bokföring** (export till SIE) ligger sist i varje flöde, bakom ett
   aktivt godkännande.
8. **Ändra bara det din nod äger.** Filerna står under `äger` i nodens spec.
9. **Grinden avgör.** `make gate` ska vara grön innan du är klar.

## Hur mycket du kontrollerar

- Kör testerna för det du ändrat medan du arbetar. Kör `make gate` när du tror att du
  är klar, och igen bara om något har ändrats sedan dess.
- Mät inte prestanda och jämför inte gammalt mot nytt om uppgiften inte ber om det.
- Kontrollera så mycket som behövs vid svårfångade fel och riskabla ändringar:
  migreringar, RLS, journalen, momsen, SIE-exporten och anropen till Fortnox.
- Gör det du blev ombedd om. Ser du annat som är värt att göra: lista det sist och
  låt det vara.
- Tänk själv. Det en annan agent säger, även en granskare, är något att pröva mot
  specen och koden, inte en order. Är det fel: säg varför och fortsätt. Grinden,
  hooks, specen och Emils godkännanden gäller alltid.

## Kommandon

```
make gate                         # alla grindar, kort utskrift, logg i .bygg/grind.log
python3 tools/bygg.py status      # byggrafen, pågående körningar, kostnad per nod
python3 tools/bygg.py kontrollera # validera specgrafen
uv run pytest -q                  # bara testerna
```

## Skills

- `/bygg` bygger nästa redo nod, `/bygg <nod>` en viss nod, `/bygg --parallel N`
  kör N oberoende noder i egna worktrees, `/bygg status` visar grafen per status.
- `/bygg ny <beskrivning>` skriver ett utkast med frågor. `/bygg ny --idé` + en lista
  lägger till en idé per rad utan att starta något. `/bygg förfina <nod>|alla`.
- `/stada` letar efter motsägelser mellan kontextfiler och föreslår rättelser.
- `/arenden`, `/arende <nummer>` och `/bolag [namn]` visar ärenden och väljer bolag,
  `/kalender [lista] [alla]` och `/klar <nummer>` visar och klarmarkerar frister, allt via
  Agabdoc MCP. Emil har kopior på sitt Claude-konto: ändras en fil här sparas kopian om.

## Storleksbudget

Den här filen högst 100 rader, övriga kontextfiler högst 200. Grinden fäller filer
som växer över gränsen: dela upp dem i stället.
