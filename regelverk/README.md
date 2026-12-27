# Regelverk: index

Lagregler på svenska med paragrafhänvisning. Både agenten och testerna läser
härifrån ([ADR 0004](../docs/adr/0004-regelverk-som-versionerad-data.md)).

Den här filen är startpunkten. De detaljerade filerna skrivs av noderna under
`specs/regelverk/` och godkänns av Emil i egna spec-PR:er.

| Fil | Innehåll | Nod |
|---|---|---|
| `bokforingslagen.md` | BFL och BFNAR 2013:2: löpande bokföring, verifikationer, rättelser, arkivering | `regelverk/bokforingslagen` |
| `moms.md` | momssatser, momsperioder, omvänd skattskyldighet | `regelverk/moms` |
| `frister.md` | frister för moms, arbetsgivardeklaration, preliminärskatt, bokslut och inkomstdeklaration | `regelverk/frister` |
| `bas/` | BAS-kontoplanen som data | `regelverk/bas` |
| `foretagsprofil.md` | vad en företagsprofil innehåller (mall, inte kunddata) | `regelverk/foretagsprofil` |

Hur deklarationsblanketter fylls i ligger inte här utan i databasen
([ADR 0011](../docs/adr/0011-blankettkompetens-i-databasen.md)).

## Domänkrav som formar arkitekturen

Källa: designdokumentet. Lagkraven blir konfiguration per tenant och invarianter
i kärnan, inte if-satser utspridda i koden. Varje rad ska få minst ett scenario.

| Krav | Källa | Konsekvens i systemet |
|---|---|---|
| Kontanta in- och utbetalningar bokförs senast påföljande arbetsdag, övrigt så snart det kan ske | BFL 5 kap. 2 §, BFNAR 2013:2 p. 3.1–3.3 | deadline-bevakning per transaktion; agenten larmar när en händelse ligger obokförd |
| Kontantmetoden får användas vid nettoomsättning normalt högst 3 mnkr; obetalda fordringar och skulder bokförs vid räkenskapsårets slut | BFL 5 kap. 2 § tredje st. | bokföringsmetod per tenant och räkenskapsår; bokslutet har ett obligatoriskt uppbokningssteg |
| Senareläggning: 50 dagar efter månad, 50 dagar efter kvartal (≤ 3 mnkr), 60 dagar efter år (små verksamheter) | BFNAR 2013:2 p. 3.6–3.8 | regelparametrar i regelpaketet, inte hårdkodade |
| Rättelse sker genom ny verifikation, det ursprungliga ska framgå | BFL 5 kap. 5 §, BFNAR 2013:2 p. 2.17–2.18 | bara rättelseverifikationer, aldrig ändring |
| Systemdokumentation och behandlingshistorik | BFL 5 kap. 11 § | varje förslag sparar modell, promptversion, indata-hash, verktygsanrop och vem som godkände |
| Arkivering till och med sjunde året efter kalenderårets slut, i Sverige | BFL 7 kap. 2 § | bokföring och underlag arkiveras i Fortnox; appen har bara kopior, i Sverige (ADR 0009, 0015) |
| AB: årsredovisning (K2/K3). Enskild firma: årsbokslut, förenklat vid ≤ 3 mnkr | BFL 6 kap. 1 och 3 §§ | bolagsform styr vilka bokslutsgrafer och rapporter som finns |

## Regler för filerna här

- Varje regel citerar källan (lag, kapitel, paragraf, stycke eller BFNAR-punkt).
- Nuläge, inte historik. Gamla lydelser finns i git och i äldre regelpaket.
- Osäkra tolkningar markeras `Att verifiera:` och blir en flervalsfråga i `/bygg förfina`.
- Högst cirka 200 rader per fil.

## Källor

- Bokföringslag (1999:1078), Riksdagen
- BFNAR 2013:2 Bokföring, Bokföringsnämnden
