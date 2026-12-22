---
id: fortnox/outbox
titel: Outbox till Fortnox med idempotens
status: utkast
beroenden: [fortnox/adapter, data/schema]
äger:
  - src/my_accountant/fortnox/outbox.py
  - tests/fortnox/test_outbox.py
kontext: [docs/adr/0009-fortnox-ar-master.md, docs/adr/0003-postgres-rls-per-tenant.md]
ensam: false
---

# Outbox till Fortnox

## Mål

En worker skickar godkända verifikationer från outboxen till Fortnox med
idempotensnyckel, så att en krasch aldrig ger dubbelbokning.

## Checklista

- Vem: workern, efter Emils godkännande.
- Oåterkalleligt: ja. Fortnox kan inte radera verifikationer.
- Test: krasch mellan anrop och kvittens ger ingen dubblett vid omstart.

## Öppna frågor

1. Hur vet vi om Fortnox redan tagit emot en verifikation efter en krasch?
   Att verifiera i Fortnox API: finns idempotensstöd, eller söker vi på en egen
   referens i verifikationstexten?
2. Att verifiera innan något skickas på riktigt: kan Fortnox ge ett borttaget nummer
   till en ny verifikation? `data/schema` antar att det inte går. Nekas ett nummer av
   `confirm` ska workern stanna och larma, aldrig skicka verifikationen igen.
