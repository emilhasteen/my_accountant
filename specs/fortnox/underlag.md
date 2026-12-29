---
id: fortnox/underlag
titel: Underlag att bifoga till verifikationen i Fortnox
status: idé
---

# Underlag till Fortnox

Varje verifikation från appen ska ha sina underlag i Fortnox (ADR 0015): den handling som
kom in, och vid behov ett konteringsunderlag som appen tar fram som PDF.
Konteringsunderlaget visar till exempel hur en återkommande faktura har delats: Emils
instruktion ordagrant, mallens version och motivering, uträkningen och vem som godkände.

Appen skriver aldrig till Fortnox (ADR 0018), så Emil bifogar filerna själv. Appen ger dem
samlade, namngivna efter verifikationen, och läser i Fortnox om de har kommit dit. Tills
dess visas verifikationen som ofullständig.

Att reda ut vid förfining: hur Excel och Word görs om till PDF, och hur en fil som redan
finns i Fortnox undviks.
