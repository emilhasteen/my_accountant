---
id: api/webbinloggning
titel: Logga in i webbläsaren för att hämta en fil
status: idé
---

# Logga in i webbläsaren

En länk från Claude till en fil öppnas i webbläsaren, där användaren loggar in med samma
inloggningstjänst som i Claude (ADR 0012). Appen kontrollerar rollen i bolaget innan
filen lämnas ut. I dag tar appen bara emot tokens från Claude och har ingen inloggning i
webbläsaren. Först används den av `fortnox/sie-export`, sedan av underlag och blanketter.
