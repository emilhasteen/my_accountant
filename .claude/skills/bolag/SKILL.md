---
name: bolag
description: Listar bolagen (tenants) som är anslutna i chatten och väljer vilket chatten gäller. Använd vid /bolag, /bolag följt av ett namn, "vilka bolag finns?", "visa tenants" eller "byt till bolag X".
---

# /bolag [namn]

Varje anslutning till Agabdoc MCP gäller ett bolag, och varje anslutning har ett eget
verktyg `vilket_bolag`. Skillen läser bara, ändrar inget och slår inte på eller av någon
anslutning.

## Lista: `/bolag`

1. Hitta alla anslutningar i chatten som har `vilket_bolag`. Laddas verktyg vid behov, sök
   efter `vilket_bolag` först. Anropa verktyget en gång per anslutning.
2. Visa svaren som en tabell, sorterad på namn:

   | Nr | Bolag | Roll | Vald |
   |---|---|---|---|

   Finns bara ett bolag är det valt. Finns flera och inget är valt: fråga vilket som gäller.
3. Skriv under tabellen att bara bolag vars anslutning är på i chatten syns. Svarar en
   anslutning med fel: ta med den på en egen rad och skriv vad som gick fel.

"Alla bolag" är ingen egen rad. Den anslutningen når bara kalendern.

## Välj: `/bolag <namn eller nummer>`

1. Hämta bolagen som ovan. Ett nummer gäller tabellen som visades senast, och saknas en
   sådan: visa listan och fråga.
2. Matcha namnet mot bolagen. Passar flera: fråga. Passar inget: säg att bolagets
   anslutning inte är på, och be Emil slå på den i chatten. Välj aldrig ett som liknar.
3. Svara på en rad: `Chatten gäller nu <bolag>.`

Därefter, tills Emil väljer ett annat:

- Använd bara det valda bolagets anslutning, även i `/arenden` och `/arende`.
- Kontrollera att `bolag` i varje svar är det valda bolaget. Är det ett annat: stanna och
  säg det innan något mer görs.
- Ändra aldrig i ett annat bolag än det valda. Ber Emil om det: låt Emil byta först.
- Undantag: "Alla bolag" får visas med `/kalender alla` och dess rader markeras med
  `/klar`. Det byter inte bolag.
- Ta inte med uppgifter från det förra bolaget efter ett byte.

Valet är en instruktion i chatten, inte en spärr. Vill Emil vara säker på att ett bolag
inte nås ska dess anslutning vara av.
