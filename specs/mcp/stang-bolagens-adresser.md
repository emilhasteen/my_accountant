---
id: mcp/stang-bolagens-adresser
titel: Stäng bolagens egna adresser när alla bolag nås med bolagskod
status: idé
---

# Stäng bolagens egna adresser

När Emil har provat `mcp/bolagskod` i Claude tas `/bolag/{tenant_id}/mcp` bort (ADR 0021).
`skapa_bolag` slutar lägga in adresser hos inloggningstjänsten och ber inte längre Emil lägga
till en anslutning, och nyckeln till tjänstens Management API tas bort från servern. Specarna
`mcp/server`, `mcp/nytt-bolag`, `mcp/nytt-bolag-med-uppgifter`, `api/grund` och `drift/server`
och `drift/README.md` ändras i samma veva.
