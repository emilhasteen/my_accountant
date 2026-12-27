# Bokföringslagen och BFNAR 2013:2

Hur bokföringen sköts löpande, rättas, avslutas och arkiveras. Kontrollerad mot gällande
lagtext i december 2026: BFL i lydelse enligt SFS 2024:342 och BFNAR 2013:2 i konsoliderad
lydelse. SFS 2026:2208 gäller från 2027 och ändrar bara 8 kap. 1 §, som inte tas upp här.

BFL är bokföringslagen (1999:1078) och BFNAR 2013:2 Bokföringsnämndens allmänna råd om
bokföring. AB är aktiebolag och EF enskild firma. Datum för årsbokslut och årsredovisning
står i [frister.md](frister.md).

En parameter skrivs `namn = värde (enhet)`. Är räkenskapsåret inte tolv månader justeras
gränserna för nettoomsättning i R-BFL-02 och R-BFL-03 (BFNAR 2013:2 p. 1.7), och i
årsfristen även antalet verifikationer och affärshändelser (p. 3.8).

## Löpande bokföring

### R-BFL-01: Tidpunkt för bokföring

Källa: BFL 5 kap. 2 §, BFNAR 2013:2 p. 3.1–3.3
Gäller: AB och EF, båda bokföringsmetoderna
Regel: Kontanta in- och utbetalningar ska bokföras senast påföljande arbetsdag, det vill
säga första dagen efter affärshändelsen som arbete utförs i verksamheten. Kontant är
sedlar, mynt, mottagna checkar och liknande, inte överföringar via bank (p. 1.9). Är det mer än
några dagar dit ska de bokföras senast dagen efter affärshändelsen. Andra affärshändelser
ska bokföras så snart det kan ske, alltså när företaget har tillräckliga uppgifter för att
bokföra dem på ett godtagbart sätt.

### R-BFL-02: Senareläggning av bokföringen

Källa: BFNAR 2013:2 p. 3.6–3.8
Gäller: AB och EF, båda bokföringsmetoderna
Regel: Bokföringen får vänta till månadsfristen efter utgången av den månad då
affärshändelsen inträffade, utan villkor om storlek. Den får vänta till kvartalsfristen
efter kvartalet om nettoomsättningen normalt är högst kvartalsfristens gräns. Den får
vänta till årsfristen efter räkenskapsåret om årsfristens alla tre gränser normalt hålls.
Fristerna gäller inte kontanta in- och utbetalningar när de ska presenteras i
registreringsordning. Är de registrerade i ett certifierat kassaregister gäller dock
månadsfristen även där (p. 3.10). Verifikationerna ska ordnas i takt med att de tas
emot eller sammanställs (p. 3.5). Med kontantmetoden räknas fristen från betalningen
(p. 3.15). En EF som håller årsfristens tre gränser och inte gör gränsöverskridande
transaktioner inom EU får i stället vänta till dagen då inkomstdeklarationen ska lämnas,
med samma undantag för kontanta betalningar (p. 3.9).
Parametrar:
- månadsfrist = 50 (dagar)
- kvartalsfrist = 50 (dagar)
- kvartalsfrist_högst_nettoomsättning = 3000000 (kr)
- årsfrist = 60 (dagar)
- årsfrist_högst_nettoomsättning = 1000000 (kr)
- årsfrist_högst_verifikationer = 50 (verifikationer)
- årsfrist_högst_affärshändelser = 250 (affärshändelser)

### R-BFL-03: Kontantmetoden

Källa: BFL 5 kap. 2 § tredje stycket
Gäller: AB och EF med kontantmetoden
Regel: Ett företag vars årliga nettoomsättning normalt är högst gränsen får vänta med att
bokföra affärshändelserna tills betalning sker. Vid räkenskapsårets utgång ska alla då
obetalda fordringar och skulder ändå bokföras. Över gränsen gäller faktureringsmetoden.
Parametrar:
- högst_nettoomsättning = 3000000 (kr)

## Verifikationer och rättelser

### R-BFL-04: Verifikationens innehåll

Källa: BFL 5 kap. 7 §
Gäller: AB och EF, båda bokföringsmetoderna
Regel: Verifikationen ska ange när den sammanställdes, när affärshändelsen inträffade, vad
den avser, vilket belopp den gäller och vilken motpart den berör. I förekommande fall ska
den också ange vilka handlingar eller andra uppgifter som ligger till grund och var de
finns. Den ska ha ett verifikationsnummer eller annat identifieringstecken, och det ska gå
att utan svårighet se sambandet med den bokförda affärshändelsen.

### R-BFL-05: Rättelse

Källa: BFL 5 kap. 5 §, BFNAR 2013:2 p. 2.17–2.18, p. 5.15
Gäller: AB och EF, båda bokföringsmetoderna
Regel: När en bokföringspost rättas ska det anges när det skedde och vem som gjorde det.
Lagen i sig tillåter flera sätt, men i en datorbaserad bokföring ska rättelsen göras med
en särskild rättelsepost, som dokumenteras med en verifikation (p. 2.17–2.18). Den som
granskar den rättade posten ska utan svårighet få veta att den är rättad. Därför rättar
appen bara med en ny verifikation. När en verifikation rättas ska det också anges när och
av vem (5 kap. 9 §), och den ursprungliga uppgiften ska klart framgå.

### R-BFL-06: Systemdokumentation och behandlingshistorik

Källa: BFL 5 kap. 11 §
Gäller: AB och EF, båda bokföringsmetoderna
Regel: Företaget ska ha en systemdokumentation som ger överblick över hur
bokföringssystemet är uppbyggt. Det ska också finnas en behandlingshistorik över de
bearbetningar som har gjorts, så att det utan svårighet går att följa och förstå hur varje
bokföringspost har behandlats.

## Avslut och arkivering

### R-BFL-07: Hur bokföringen avslutas

Källa: BFL 6 kap. 1 och 3 §§
Gäller: AB och EF, båda bokföringsmetoderna
Regel: AB avslutar varje räkenskapsår med en årsredovisning. EF avslutar med ett
årsbokslut, som får vara förenklat om nettoomsättningen normalt är högst gränsen. En stor
EF ska i stället upprätta årsredovisning. Den är stor om mer än ett av tre villkor är
uppfyllt båda de två senaste räkenskapsåren: fler än 50 anställda i medeltal, mer än
40 mnkr i balansomslutning eller mer än 80 mnkr i nettoomsättning (6 kap. 1 § första
stycket 6).
Parametrar:
- förenklat_årsbokslut_högst_nettoomsättning = 3000000 (kr)

### R-BFL-08: Arkivering

Källa: BFL 7 kap. 2 §
Gäller: AB och EF, båda bokföringsmetoderna
Regel: Räkenskapsinformationen ska bevaras till och med sjunde året efter utgången av det
kalenderår då räkenskapsåret avslutades. Den ska vara varaktig och lätt åtkomlig och
förvaras i Sverige, i ordnat skick och på ett betryggande och överskådligt sätt.
Elektroniska handlingar får finnas i ett annat EU-land om platsen är anmäld till
Skatteverket och övriga villkor i 7 kap. 3 a § är uppfyllda. Bokföringen arkiveras i
Fortnox. Appens databas är en kopia och inget arkiv.
Parametrar:
- bevarandetid = 7 (år)
