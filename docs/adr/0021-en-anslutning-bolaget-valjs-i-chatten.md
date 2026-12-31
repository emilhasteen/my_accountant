# 0021: En anslutning för alla bolag, och varje chatt väljer bolag

Status: accepterad
Kompletterar: 0003, 0012, 0016, 0017 och 0019. Där de säger att varje bolag har en egen
anslutning, eller att "Alla bolag" bara når kalendern, gäller den här i stället.

## Sammanhang

[ADR 0012](0012-extern-inloggning.md) gav varje bolag en egen anslutning, för att två
chattar inte skulle dela ett "aktivt bolag". Skyddet byggde på att bara rätt anslutning är
på i chatten. Emil har sett att en anslutning som slås på i en chatt också slås på i andra.
Claudes dokumentation säger att reglaget gäller per chatt, men en öppen felrapport beskriver
samma sak som Emil (github.com/anthropics/claude-code/issues/115558). Någon inställning för
anslutningar per Claude-projekt har vi inte hittat. Vad som är på går alltså inte att lita på,
och servern kan inte märka att Emil menade ett annat bolag.

## Beslut

- Alla bolag nås genom en anslutning, den som i dag heter "Alla bolag". Vad som är påslaget
  i andra chattar spelar då ingen roll.
- Chatten väljer bolag med bolagets namn. Servern svarar med en bolagskod, som krävs i
  varje anrop om ett bolags bokföring, ärenden, avstämning, uppgifter, Fortnox-koppling
  eller egen kalender. Utan giltig kod nekas anropet.
- Servern sparar inget "aktivt bolag". Valet finns bara i koden, så två chattar kan arbeta
  med olika bolag samtidigt.
- Koden pekar ut bolaget men ger ingen behörighet. Inloggningen och rollen prövas i varje
  anrop, och en kod gäller bara för den användare som fick den.
- Ett bolag anges aldrig med namn eller tenant-id i något annat verktyg än valet.
- Valet är ett eget steg som Emil godkänner i Claude. Koden innehåller bolagets namn i
  kortform och går ut efter ett dygn, så att en gammal chatt måste bekräfta sitt bolag.
- Kalendern för alla bolag och nya bolag fungerar utan valt bolag, som förut.
- Varje anrop om ett bolag är en egen `tenant_session`. RLS (ADR 0003) är oförändrad.

## Alternativ som valdes bort

| Alternativ | Varför inte |
|---|---|
| En anslutning per bolag, men namnet krävs i varje anrop | Emil måste ändå hålla reda på reglagen, och varje bolag laddar alla verktyg en gång till |
| Ett Claude-projekt per bolag | en instruktion i projektet är ingen spärr |
| Servern minns valt bolag | två chattar delar valet, och den ena byter bolag åt den andra |

## Konsekvenser

- Claude kan fortfarande välja fel bolag från början. Skyddet är Emils godkännande av valet,
  bolagets namn i varje svar och namnet i det som godkänns före export.
- Väljer Emil "Always allow" för valet i Claude försvinner det godkännandet.
- Servern vet inte vilken chatt som anropar. En kod som följer med till en annan chatt
  fungerar där tills den går ut, men svaren visar fortfarande bolagets namn.
- En token når alla bolag där användaren har en roll, i stället för ett. Text i ett bolags
  underlag skulle kunna försöka få Claude att byta bolag. Bytet kräver då ett nytt val.
- Ett nytt bolag behöver ingen egen adress hos inloggningstjänsten och ingen ny anslutning.
