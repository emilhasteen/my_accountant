# 0020: Appen lämnar en SIE-fil och visar konteringen i chatten, Emil gör resten

Status: accepterad
Kompletterar: 0018

## Sammanhang

[ADR 0018](0018-appen-skriver-aldrig-till-fortnox.md) säger att appen aldrig skriver till
Fortnox och att ny bokföring exporteras som SIE. Den säger inte vad Emil ser i Claude. En
SIE-fil är svår att läsa, så utan konteringen i chatten läser Emil in något osett.

## Beslut

- Appen skriver aldrig till Fortnox, inte heller bokföring. Det gäller alla flöden:
  underlag, mallar, avstämning, moms, bokslut och rättelser.
- Ny bokföring lämnar appen på ett enda sätt: som en SIE-fil, med konteringen i chatten.
- Konteringen är en tabell per verifikation: bokföringsdag, text, och för varje rad konto,
  kontonamn, debet och kredit, med summan sist. Den visas när Emil ska godkänna och igen
  när filen skapas.
- Kod tar fram tabellen, ur samma verifikation som filen. Claude visar den som den är och
  räknar eller sammanfattar inget i den.
- Därifrån tar Emil vid: läser in filen i Fortnox, slutför importen och bifogar underlagen.

## Konsekvenser

- Appen vet inte om eller när filen läses in. Det syns först vid nästa hämtning.
- Själva filen går inte via chatten, där teckentabellen kan gå förlorad. Den hämtas med en
  länk (`fortnox/sie-export`).
