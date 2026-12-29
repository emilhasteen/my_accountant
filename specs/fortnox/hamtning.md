---
id: fortnox/hamtning
titel: Hämta bokföringen från Fortnox till kopian
status: utkast
beroenden: [fortnox/adapter, data/schema]
äger:
  - src/my_accountant/fortnox/fetch.py
  - tests/fortnox/test_fetch.py
kontext: [docs/adr/0009-fortnox-ar-master.md, docs/adr/0018-appen-skriver-aldrig-till-fortnox.md, docs/arkitektur.md]
ensam: false
---

# Hämtningen från Fortnox

## Mål

Allt som är bokfört i Fortnox hämtas till kopian, oavsett om det bokfördes via appen
eller direkt i Fortnox. Fortnox är master, och appen skriver aldrig dit (ADR 0018). En
verifikation som har exporterats (`fortnox/sie-export`) känns igen på sin referens och får
sitt nummer.

## Checklista

- Vem: ett schemalagt jobb per bolag, och appen när den behöver färska uppgifter.
- Bolagsformer och bokföringsmetod: samma för alla.
- Lagregler: inga egna.
- Oåterkalleligt: inget. Kopian kan byggas om.
- Test: inspelade Fortnox-svar; en avbruten hämtning lämnar kopian som den var.

## Öppna frågor

1. När hämtas det? A) varje natt och före varje nytt förslag (rekommenderas), B) bara
   varje natt.
2. Hur långt tillbaka? A) alla räkenskapsår som finns i Fortnox (rekommenderas),
   B) innevarande och föregående år.
3. Vad mer än verifikationer? A) kontoplan, räkenskapsår, låst period och kopplade
   underlag (rekommenderas), B) även kunder, leverantörer och fakturor från början.
4. En verifikation har försvunnit i Fortnox. A) den markeras som borttagen i kopian
   och du får veta det (rekommenderas), B) den tas bort utan besked.
5. Ingående balanser behövs för rätt saldo på balanskonton. A) hämta dem per konto och
   räkenskapsår från Fortnox (rekommenderas), B) räkna fram dem ur tidigare år.
