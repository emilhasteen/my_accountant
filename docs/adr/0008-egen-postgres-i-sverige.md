# 0008: Egen Postgres i Sverige

Status: ersatt av 0014

## Sammanhang

Databasen har en kopia av bokföringen (ADR 0009) och uppgifter som bara finns i appen.
En del av dem kan vara räkenskapsinformation, till exempel anteckningar om hur en post
har behandlats (BFL 1 kap. 2 § 9 c). Sådan information ska förvaras i Sverige (BFL
7 kap. 2 §). Ett annat EU-land går, men kräver bland annat anmälan till Skatteverket
(BFL 7 kap. 3 a §). Alternativet var Supabase i en EU-region.

## Beslut

Databasen är en vanlig Postgres i Sverige. Koden använder inget som bara finns hos en
viss leverantör.

## Konsekvenser

- Vi ansvarar för drift, uppgraderingar och säkerhetskopior. Även kopiorna ligger i Sverige.
- Inloggning och fillagring ingår inte, utan byggs eller väljs separat.
