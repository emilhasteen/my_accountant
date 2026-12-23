# 0015: Appen är aldrig master för räkenskaperna, underlag bifogas i Fortnox

Status: accepterad
Kompletterar: 0009

## Sammanhang

Enligt ADR 0009 är Fortnox master för bokföringen, men appen är master för ärenden,
förslag och godkännanden. Räkenskapsinformation är mer än verifikationer. Dit hör också
handlingar som en verifikation hänvisar till, behandlingshistorik, avtal av särskild
betydelse och uppgifter som behövs för att följa en bokföringspost (BFL 1 kap. 2 § 9).

## Beslut

- Inget som appen hanterar är master för räkenskaperna. Försvinner appen och dess databas
  ska räkenskaperna fortfarande vara kompletta i Fortnox.
- Ett underlag som bokföringen kräver bifogas till verifikationen i Fortnox. Det gäller
  även underlag som appen eller Emil har tagit fram, till exempel hur en elräkning har
  delats mellan verksamheten och privat.
- En verifikation från appen är klar först när underlagen är bifogade i Fortnox. Innan
  dess visas den som ofullständig.
- Leder ett ärende till en bokföring följer det som behövs för att förstå den med till
  Fortnox: handlingen och en kort förklaring.
- Appen får ha en arbetskopia av ett underlag. Kopian får tas bort. Originalet får bara
  tas bort ur appen när det finns i Fortnox.

## Vad som stannar i appen

Utkast, förslag som inte blev bokförda, mallar, anteckningar om arbetet, blankettkompetens
och inställningar. Appen är master för dem, och de behöver säkerhetskopior.

## Att verifiera

- Hur mycket av appens behandlingshistorik (BFL 5 kap. 11 §) som måste finnas i Fortnox:
  mallens version, instruktionen, modellen och vem som godkände. Stäm av med revisor.
  Tills dess bifogas mallens version, instruktionen, fördelningen och vem som godkände.
- Fortnox API: att en fil går att koppla till en redan bokförd verifikation och till en i
  en låst period. API:t kopplar en fil med serie och nummer
  (fortnox.se/developer, Best practices, Vouchers).
- Filtyper: Fortnox anger PDF, TIF och JPG. Excel och Word måste göras om till PDF. En
  överföring får inte riskera att information ändras eller försvinner (BFL 7 kap. 6 §).

## Konsekvenser

- Kön till Fortnox skickar både verifikationer och filer (`fortnox/outbox`,
  `fortnox/underlag`).
- Databasen ligger ändå i Sverige (ADR 0008 och 0014), eftersom kopior och anteckningar kan
  innehålla räkenskapsinformation.
