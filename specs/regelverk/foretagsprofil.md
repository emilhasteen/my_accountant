---
id: regelverk/foretagsprofil
titel: Mall för företagsprofilen per tenant
status: utkast
beroenden: [regelverk/bokforingslagen]
äger:
  - regelverk/foretagsprofil.md
  - tests/regelverk/test_foretagsprofil.py
kontext: [regelverk/README.md, docs/adr/0007-minne-per-tenant.md]
ensam: false
---

# Mall för företagsprofilen

## Mål

Beskriver vad en företagsprofil innehåller: bolagsform, räkenskapsår,
bokföringsmetod, momsperiod, om bolaget är arbetsgivare, betalar preliminärskatt,
handlar inom EU eller har ett momsunderlag över 40 mnkr, bransch, vanliga
leverantörer och egna konteringsregler. Mallen ligger i repot. Varje tenants ifyllda profil är
körtidsdata i databasen ([ADR 0007](../../docs/adr/0007-minne-per-tenant.md)).

## Checklista

- Vem: agenten läser profilen som kontext. Emil godkänner varje ändring.
- Startar: när en tenant skapas och när agenten föreslår en ändring.
- Bolagsformer: AB och enskild firma, med olika obligatoriska fält.
- Bokföringsmetod: ett fält per räkenskapsår.
- Lagregler: inga egna; profilen pekar på regelpaketet.
- Oåterkalleligt: inget. Ändringar är versionerade.
- Test: mallens obligatoriska fält finns, och exempelprofilen validerar.

## Öppna frågor

1. Format? A) strukturerad data med ett fritextfält (rekommenderas, `karna/kalender`
   behöver fälten), B) fritext på svenska med fasta rubriker.
2. Ska egna konteringsregler stå i profilen eller bara som bokföringsmallar
   (`minne/bokforingsmallar`)? Rekommendation: bara mallar, så att de är testbara.
