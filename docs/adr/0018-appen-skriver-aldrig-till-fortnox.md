# 0018: Appen läser bara från Fortnox, ny bokföring exporteras som SIE

Status: accepterad
Kompletterar: 0009 och 0015. Där de säger att appen skickar något till Fortnox gäller
den här i stället.

## Sammanhang

Emil vill inte att det finns någon kod som kan ändra något i Fortnox. Fortnox behörigheter
hjälper inte till: varje behörighet ger både läsning och skrivning, och det går inte att
bara få läsa (fortnox.se/developer, Scopes). Skyddet måste därför finnas i vår egen kod.

## Beslut

- Appen läser från Fortnox API och gör aldrig något annat där. Bara `GET` är tillåtet. Det
  gäller verifikationer, filer, register och inställningar, i alla miljöer.
- Enda undantaget är inloggningen: att hämta och förnya en token kräver `POST` till
  Fortnox inloggningsadress. Den koden ligger för sig och når aldrig bokföringen.
- Grinden fäller kod som kan skriva till Fortnox (`grund/byggloop`), och klienten vägrar
  allt utom `GET` när den körs (`fortnox/adapter`).
- En godkänd verifikation väntar i kön och exporteras som en SIE-fil av typ 4
  (`fortnox/sie-export`). Emil läser själv in filen i Fortnox.
- En exporterad verifikation är inte bokförd. Den är det först när hämtningen har hittat
  den i Fortnox, med det nummer Fortnox gav den.
- En SIE-fil kan inte bära underlag. Emil bifogar dem själv i Fortnox, och appen säger
  vilka som hör till vilken verifikation. Kravet i ADR 0015 på att underlagen ska finnas i
  Fortnox gäller oförändrat.

## Konsekvenser

- Det oåterkalleliga steget är Emils inläsning, utanför appen. Godkännandet i appen krävs
  ändå innan något exporteras.
- Samma fil kan läsas in två gånger. Varje verifikation behöver därför en referens som
  hämtningen känner igen, så att en dubblett upptäcks.
- Fortnox kan ångra den senaste SIE-importen, men inte om något har bokförts i samma serie
  efteråt (support.fortnox.se, Importera SIE-fil).
- Perioder låses i Fortnox av Emil. Appen kan bara föreslå det.
- Att appen ska få skriva till Fortnox kräver en ny ADR som Emil har godkänt.
