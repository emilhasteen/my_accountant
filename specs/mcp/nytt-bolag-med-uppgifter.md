---
id: mcp/nytt-bolag-med-uppgifter
titel: Skapa ett bolag med alla uppgifter i ett steg
status: utkast
beroenden: [mcp/nytt-bolag, minne/organisationsnummer]
äger:
  - src/my_accountant/mcp/new_company.py
  - src/my_accountant/mcp/all_companies.py
  - src/my_accountant/mcp/onboarding_tools.py
  - tests/mcp/test_new_company.py
  - tests/mcp/test_new_company_facts.py
  - tests/mcp/test_all_companies.py
kontext:
  - docs/adr/0016-anslutning-for-alla-bolags-kalendrar.md
  - docs/adr/0017-nya-bolag-skapas-fran-alla-bolag.md
  - specs/mcp/nytt-bolag.md
  - specs/mcp/onboarding.md
  - specs/minne/organisationsnummer.md
  - regelverk/foretagsprofil.md
ensam: true
---

# Nytt bolag med uppgifter

## Mål

Emil skriver till exempel "skapa Exempel Bygg, enskild firma, kvartalsmoms, inga anställda,
från 1 januari 2026". Claude frågar en gång om allt som saknas, visar en tabell och skapar
bolaget med alla uppgifter när Emil säger ja. Bolagets frister syns direkt i "Alla bolag".
Allt sker i samma chatt.

## Handgrepp

| I dag | Efter |
|---|---|
| Be Claude skapa bolaget | Be Claude skapa bolaget, gärna med uppgifterna i samma mening |
| Lägg till anslutningen, logga in, öppna en ny chatt | Behövs först för bokföring och ärenden |
| Svara på 11 obligatoriska frågor | Svara på det som saknas, i ett meddelande |
| Skriv in numret, även ett personnummer | AB: i samma svar. Enskild firma: senare, på servern |
| Godkänn uppgifterna | Säg ja en gång, till både bolaget och uppgifterna |

## Checklista

- Vem: den som får skapa bolag (`mcp/nytt-bolag`).
- Startar: ett verktygsanrop från "Alla bolag".
- Bolagsformer: AB och enskild firma, med uppgifter enligt mallen.
- Bokföringsmetod: en av uppgifterna.
- Lagregler: en enskild firma har kalenderår (BFL 3 kap. 1 §).
- Oåterkalleligt: inget. Uppgifterna ändras sedan i bolagets egen anslutning.
- Test: scenarierna via MCP-klienten mot riktig Postgres och den låtsade
  inloggningstjänsten. Invarianter: ett bolag skapas aldrig med halva uppgifter, och inget
  värde sparas som inte har visats i `prova_nytt_bolag`.

## Gränssnitt

- `prova_nytt_bolag(namn, fran, uppgifter)` ändrar inget. Det svarar med:
  - `uppgifter`: en rad per uppgift med värde, från vilken dag och var värdet kommer:
    `svar` eller `följer av`, med skälet.
  - `fragor`: alla frågor som är kvar, på en gång, med möjliga svar.
  - `fel`: varje värde som inte går att använda, med uppgiftens namn.
- `skapa_bolag(namn, anrop_id, fran?, uppgifter?)`: skapar bolaget och första versionen av
  profilen i samma transaktion. Saknas en obligatorisk uppgift skapas inget. Utan
  uppgifter fungerar det som i `mcp/nytt-bolag`.
- Verktygen har samma namn, svar och prövning av uppgifterna som `mcp/onboarding`.
- `fran` är en enda dag för alla uppgifter. Har något ändrats sedan dess läggs ändringen in
  efteråt, i bolagets egen anslutning.
- Två värden får följa av andra, och visas då med skälet innan Emil säger ja:
  - räkenskapsåret slutar i december för en enskild firma (BFL 3 kap. 1 §),
  - momsunderlaget är högst 40 miljoner kronor när Emil har angett en nettoomsättning på
    högst 20 miljoner. Däremellan och uppåt ställs frågan.
  Inget annat antas.
- Verktygsbeskrivningen säger till Claude att ställa alla frågor i ett numrerat meddelande,
  så att Emil kan svara "1 kvartal, 2 nej", och att aldrig be om ett personnummer.
- Svaret innehåller de närmaste fristerna, adressen till bolagets egen anslutning och vad
  som är kvar: anslutningen när bokföring eller ärenden ska hanteras, och numret för en
  enskild firma.
- Tjänsten för inloggning, behörigheten och skyddet mot dubbletter är som i `mcp/nytt-bolag`.
  Samma `anrop_id` med andra uppgifter ger `IDEMPOTENCY_KEY_REUSED`.

## Utanför

- Att visa eller ändra uppgifterna i ett bolag som redan finns från "Alla bolag".
- Att lägga till anslutningen i Claude. Det kan bara Emil göra.
- Att hämta uppgifter från Fortnox (`fortnox/bolagsuppgifter`) eller från myndigheter.

## Öppna frågor

1. Får "Alla bolag" också ta emot uppgifterna om ett bolag när det skapas? ADR 0017 säger
   att de läggs in i bolagets egen anslutning, så ett ja kräver en ny ADR.
   A) Ja, bara i samma steg som bolaget skapas (rekommenderas: hela uppläggningen sker i en
   chatt, och kalendern fungerar utan en ny anslutning).
   B) Nej. Då krävs anslutningen först, men frågorna ställs på en gång där.
