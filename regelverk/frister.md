# Frister för återkommande skyldigheter

Vad ett bolag återkommande ska lämna, betala eller upprätta, och när. `karna/kalender`
räknar ut datumen ur parametrarna. Kontrollerad mot gällande lagtext i december 2026.

SFL är skatteförfarandelagen (2011:1244), ABL aktiebolagslagen (2005:551), ÅRL
årsredovisningslagen (1995:1554) och BFL bokföringslagen (1999:1078).

"Större" är den som redovisar moms på ett beskattningsunderlag som beräknas överstiga
40 mnkr för beskattningsåret, utan unionsinterna förvärv och import. Bolaget anger det
per år. Momsperioden är också en uppgift per bolag och kan ändras över tiden.

En parameter skrivs `namn = värde (enhet)`. `dag_januari` gäller i stället för `dag` när
fristen infaller i januari, och motsvarande för andra månader.

## Frister

### R-FRIST-01: Moms, månad

Källa: SFL 26 kap. 26 och 27 §§
Gäller: ej större
Regel: Momsdeklarationen ska ha kommit in och momsen vara betald senast den 12:e i andra
månaden efter perioden, i januari och augusti senast den 17:e.
Parametrar:
- månader_efter = 2 (månader)
- dag = 12 (dag i månaden)
- dag_januari = 17 (dag i månaden)
- dag_augusti = 17 (dag i månaden)

### R-FRIST-02: Moms, månad

Källa: SFL 26 kap. 30 §
Gäller: större
Regel: Senast den 26:e i månaden efter perioden, i december senast den 27:e.
Parametrar:
- månader_efter = 1 (månader)
- dag = 26 (dag i månaden)
- dag_december = 27 (dag i månaden)

### R-FRIST-03: Moms, kvartal

Källa: SFL 26 kap. 26 §
Gäller: ej större
Regel: Senast den 12:e i andra månaden efter kvartalet, i augusti senast den 17:e.
Parametrar:
- månader_efter = 2 (månader)
- dag = 12 (dag i månaden)
- dag_augusti = 17 (dag i månaden)

### R-FRIST-04: Moms, helår

Källa: SFL 26 kap. 33 a §
Gäller: EF utan EU-handel
Regel: Senast den 12 maj året efter beskattningsåret.
Parametrar:
- senast = 05-12 (månad-dag)

### R-FRIST-05: Moms, helår

Källa: SFL 26 kap. 33 b §
Gäller: AB utan EU-handel
Regel: Vid elektronisk inlämning beror sista dagen på när beskattningsåret går ut. Går det
ut en annan dag än de fyra gäller nästa av dem (SFL 3 kap. 5 §).
Parametrar:
- slut_31_december = 08-17 (månad-dag)
- slut_30_april = 12-12 (månad-dag)
- slut_30_juni = 01-17 (månad-dag)
- slut_31_augusti = 04-12 (månad-dag)

### R-FRIST-06: Moms, helår

Källa: SFL 26 kap. 33 §
Gäller: med EU-handel
Regel: Senast den 26:e i andra månaden efter beskattningsåret, i december senast den 27:e.
Parametrar:
- månader_efter = 2 (månader)
- dag = 26 (dag i månaden)
- dag_december = 27 (dag i månaden)

### R-FRIST-07: Arbetsgivardeklaration

Källa: SFL 26 kap. 26 och 32 §§
Gäller: ej större
Regel: Senast den 12:e i månaden efter utbetalningen, i januari och augusti senast den 17:e.
Parametrar:
- månader_efter = 1 (månader)
- dag = 12 (dag i månaden)
- dag_januari = 17 (dag i månaden)
- dag_augusti = 17 (dag i månaden)

### R-FRIST-08: Arbetsgivardeklaration

Källa: SFL 26 kap. 30 §, 62 kap. 3 §
Gäller: större
Regel: Deklarationen ska ha kommit in senast den 26:e i månaden efter utbetalningen, i
december senast den 27:e. Skatteavdrag och arbetsgivaravgifter betalas redan den
12:e, i januari den 17:e.
Parametrar:
- månader_efter = 1 (månader)
- dag = 26 (dag i månaden)
- dag_december = 27 (dag i månaden)
- betalning_dag = 12 (dag i månaden)
- betalning_dag_januari = 17 (dag i månaden)

### R-FRIST-09: Debiterad preliminärskatt

Källa: SFL 62 kap. 4 §
Gäller: F-skatt eller särskild A-skatt
Regel: Betalas med lika stora belopp den 12:e varje månad, i januari och augusti den 17:e.
Större betalar den 12:e även i augusti. Betalningarna går från beskattningsårets andra
månad till och med månaden efter dess utgång. Går beskattningsåret ut en annan dag än
31 december, 30 april, 30 juni eller 31 augusti räknas månaderna från det år som går ut
på nästa av de dagarna (SFL 3 kap. 5 §).
Parametrar:
- dag = 12 (dag i månaden)
- dag_januari = 17 (dag i månaden)
- dag_augusti = 17 (dag i månaden)
- dag_augusti_större = 12 (dag i månaden)
- första_månad = 2 (månad i beskattningsåret)
- månader_efter_årets_slut = 1 (månader)

### R-FRIST-10: Inkomstdeklaration 2

Källa: SFL 32 kap. 2 §
Gäller: AB
Regel: Vid elektronisk inlämning beror sista dagen på när beskattningsåret går ut. Går det
ut en annan dag än de fyra gäller nästa av dem (SFL 3 kap. 5 §).
Parametrar:
- slut_31_december = 08-01 (månad-dag)
- slut_30_april = 12-01 (månad-dag)
- slut_30_juni = 01-15 (månad-dag)
- slut_31_augusti = 04-01 (månad-dag)

### R-FRIST-11: Inkomstdeklaration 1

Källa: SFL 32 kap. 1 §
Gäller: EF
Regel: Lämnas med bilaga NE senast den 2 maj året efter beskattningsåret.
Parametrar:
- senast = 05-02 (månad-dag)

### R-FRIST-12: Årsstämma

Källa: ABL 7 kap. 10 §
Gäller: AB
Regel: Hålls inom sex månader från räkenskapsårets utgång.
Parametrar:
- månader_efter = 6 (månader)

### R-FRIST-13: Årsredovisning

Källa: ÅRL 8 kap. 3 och 6 §§
Gäller: AB
Regel: Ska ha kommit in till Bolagsverket inom en månad efter att stämman fastställde
resultat- och balansräkningen. Har den inte kommit in inom sju månader från
räkenskapsårets utgång tas en förseningsavgift ut. Parametern `månader_efter` är den
yttre gränsen för avgiften; fristen räknas från fastställelsen.
Parametrar:
- månader_efter_fastställelse = 1 (månader)
- månader_efter = 7 (månader)

### R-FRIST-14: Årsbokslut

Källa: BFL 6 kap. 7 §
Gäller: EF
Regel: Färdigställs så snart det kan ske, senast sex månader efter räkenskapsårets utgång.
Parametrar:
- månader_efter = 6 (månader)

## När sista dagen är en helgdag

Helgregeln är ingen egen frist och har därför inga parametrar. Den flyttar de andra.

### R-FRIST-15: Helgregel

Källa: Lagen (1930:173) om beräkning av lagstadgad tid, 2 §
Gäller: alla frister ovan
Regel: Infaller sista dagen på en lördag, söndag, annan allmän helgdag, midsommarafton,
julafton eller nyårsafton får åtgärden göras nästa vardag.
