---
id: minne/arendebilagor
titel: Bilagor till ärenden som Claude kan läsa igen
status: idé
---

# Bilagor till ärenden

Emil sparar filer (PDF, Excel, Word och textfiler) till ett pågående ärende. När ärendet
tas upp igen läser Claude dem på nytt vid behov, utan att Emil bifogar dem en gång till.

Bilagan är en arbetskopia, och ärendebanken är inget arkiv (ADR 0015). Leder ärendet till
en bokföring som kräver filen bifogas den till verifikationen i Fortnox via
`fortnox/underlag`. Filerna får ligga på samma plats som databasen (ADR 0014).

I dag sparas bara den tolkade texten (`minne/arenden`). Att reda ut vid förfining: hur
filen kommer från chatten till servern, hur appen vet att en bilaga krävs som underlag,
och när en bilaga får tas bort. En fil som krävs i bokföringen tas aldrig bort innan den
finns i Fortnox.
