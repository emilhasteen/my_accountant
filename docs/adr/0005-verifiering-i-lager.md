# 0005: Verifiering i lager

Status: accepterad

## Sammanhang

Koden skrivs till stor del av en AI. Ett test som skrivs av samma agent som koden
bevisar lite. Varje lager behöver ett orakel som inte är koden själv.

## Beslut

- Kärnan: egenskapsbaserade tester och tillståndsmaskintester på invarianterna,
  mutationstestning med mål ≥ 90 % dödade mutanter i `ledger/` och `rules/`.
- Regelverket: Gherkin på svenska som citerar lagen.
- Integrationen: Fortnox som facit (inspelade kontrakt, nattligt livekontrakt,
  differentialtest via SIE).
- API och databas: Schemathesis, pgTAP, Testcontainers. Inga mockar av databasen.
- Agenterna: evals mot märkt facit ur egen SIE-historik, med hårda mått.
- Validering sker i kod, aldrig genom att en LLM bedömer en annan LLM:s siffror.

## Konsekvenser

Detaljerna och vilka noder som inför vad står i [docs/verifiering.md](../verifiering.md).
