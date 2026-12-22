# 0009: Fortnox är master, databasen är en kopia

Status: accepterad
Ersätter: 0001

## Sammanhang

Bokföringen ligger i Fortnox, och en del av den görs även i fortsättningen direkt där.
Verifikationerna har olika serier beroende på vad som bokförs, till exempel A12, L5
och D4. Appen ska aldrig vara master för bokföringen.

## Beslut

- Fortnox är master för verifikationer, nummer, räkenskapsår och låsta perioder.
- Appen hämtar allt och sparar en kopia. Bara hämtningen får skriva i kopian.
- En ny verifikation från appen är ett utkast i kön till Fortnox. Den syns i kopian
  först när den har hämtats därifrån, med det nummer Fortnox gav den.
- Skiljer sig kopian från Fortnox gäller Fortnox.
- Varje tenant har en koppling till Fortnox.

## Konsekvenser

- Delar av ADR 0003 gäller inte längre: verifikationen och outbox-raden skrivs inte
  tillsammans, eftersom bara outbox-raden skrivs. RLS och tenant från sessionen gäller.
- Kärnan validerar utkast innan de köas, och räknar på kopian. Saldon visar när
  hämtningen senast gjordes, och det som väntar i kön visas för sig.
- Arkiveringen av den bokföring som ligger i Fortnox sker där. Kopian är inget arkiv
  och ska kunna byggas om från Fortnox.
- Det som bara finns i appen, till exempel ärenden, förslag och godkännanden, är
  appen master för. Det kan inte byggas om och behöver säkerhetskopior.
- Att verifiera mot Fortnox API: att en serie måste vara markerad som manuell för att
  ta emot verifikationer via API:t (Pleos hjälpsidor beskriver det), och hur låst
  period läses ut.
