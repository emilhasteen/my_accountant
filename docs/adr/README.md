# Arkitekturbeslut (ADR)

Ett beslut per fil, numrerat i ordning. Läs bara beslut med status `accepterad`
eller `föreslagen`; ett `ersatt` beslut gäller inte längre.

## Regler

- En ADR redigeras aldrig i efterhand (utom status-raden när den ersätts).
- Ett ändrat beslut blir en ny ADR som anger `Ersätter: NNNN`. Den gamla får
  status `ersatt av NNNN`.
- En byggare får lägga till en ADR i sin nod-PR när den upptäcker något bestående,
  till exempel hur Fortnox avrundar moms.
- Högst cirka 200 rader. Ett beslut som behöver mer är flera beslut.

## Mall

```
# NNNN: Rubrik i nuläge

Status: föreslagen | accepterad | ersatt av NNNN
Ersätter: NNNN (om någon)

## Sammanhang
## Beslut
## Konsekvenser
```

## Index

| Nr | Beslut | Status |
|---|---|---|
| [0001](0001-fortnox-legal-huvudbok.md) | Fortnox är legal huvudbok, vår databas en skuggliggare | ersatt av 0009 |
| [0002](0002-python-fastapi-mcp-langgraph.md) | En Python-kodbas: FastAPI, MCP-server, LangGraph | accepterad |
| [0003](0003-postgres-rls-per-tenant.md) | Postgres med RLS per tenant, append-only journal | accepterad |
| [0004](0004-regelverk-som-versionerad-data.md) | Regelverk som versionerad data i svenska kontextfiler | accepterad |
| [0005](0005-verifiering-i-lager.md) | Verifiering i lager med oberoende orakel | accepterad |
| [0006](0006-byggloopen.md) | Byggloopen: specheadrar som graf, git som sanning | accepterad |
| [0007](0007-minne-per-tenant.md) | Minne per tenant i vår data, inte i LangGraphs store | föreslagen |
| [0008](0008-egen-postgres-i-sverige.md) | Egen Postgres i Sverige | accepterad |
| [0009](0009-fortnox-ar-master.md) | Fortnox är master, databasen är en kopia | accepterad |
| [0010](0010-mallar-ur-instruktioner.md) | Mallar skapas också ur instruktioner | föreslagen |
| [0011](0011-blankettkompetens-i-databasen.md) | Blankettkompetens växer fram i samtal och sparas i databasen | föreslagen |
| [0012](0012-extern-inloggning.md) | Inloggning via en extern OAuth-tjänst, en anslutning per bolag | accepterad |
| [0013](0013-blankettregler-gissar-aldrig.md) | Blankettregler räknar aldrig med ett gissat värde | föreslagen |
| [0014](0014-en-server-i-sverige.md) | En server i Sverige med egen Postgres | accepterad |
| [0015](0015-appen-ar-aldrig-master.md) | Appen är aldrig master för räkenskaperna, underlag bifogas i Fortnox | accepterad |
| [0016](0016-anslutning-for-alla-bolags-kalendrar.md) | En anslutning för alla bolags kalendrar | accepterad |
| [0017](0017-nya-bolag-skapas-fran-alla-bolag.md) | Nya bolag skapas från anslutningen "Alla bolag" | accepterad |
| [0018](0018-appen-skriver-aldrig-till-fortnox.md) | Appen läser bara från Fortnox, ny bokföring exporteras som SIE | accepterad |
| [0019](0019-uppgifter-nar-bolaget-skapas.md) | Uppgifterna läggs in när bolaget skapas, personnummer aldrig via Claude | accepterad |
| [0020](0020-filen-och-konteringen-ar-allt-appen-lamnar.md) | Appen lämnar en SIE-fil och visar konteringen i chatten, Emil gör resten | accepterad |
| [0021](0021-en-anslutning-bolaget-valjs-i-chatten.md) | En anslutning för alla bolag, och varje chatt väljer bolag | accepterad |
