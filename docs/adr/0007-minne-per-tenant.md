# 0007: Minne per tenant i vår data

Status: föreslagen

## Sammanhang

Agenten ska lära sig hur varje bolag brukar bokföra (samma leverantör, samma konto)
utan att lärdomen blir osynlig eller otestbar. LangGraph har en egen store för
långtidsminne, men den ligger utanför vår RLS och syns inte i revisionsspåret.

## Beslut

Minnet per tenant ligger i vår egen data, bakom RLS:

1. **Företagsprofil**: uppgifter per tenant i fasta fält (bolagsform, bokföringsmetod,
   momsperiod med mera) och en fritext, versionerad i databasen. Varje ändring är ett
   förslag som Emil godkänner. Hur leverantörer konteras står i mallarna, inte här.
2. **Bokföringsmallar**: versionerade mallar i Postgres (leverantör → konton,
   momskod, kostnadsställe). En mall skapas ur upprepade godkännanden och kan
   stängas av.
3. **Likhetssökning**: pgvector över tenantens egna godkända verifikationer, så att
   agenten kan hitta "en sådan här" och visa den som underlag.

LangGraph-checkpoints används bara för körningens tillstånd, inte som minne.

## Konsekvenser

- Allt agenten "minns" går att visa, testa och stänga av.
- Ett förslag som bygger på en mall eller en liknande verifikation anger den i
  underlaget och i revisionsspåret.
