# Verifiering i lager

Varje lager har ett eget, oberoende orakel. Inget lager litar på att lagret ovanför
testar det. Källa: designdokumentet, avsnittet "Verifieringsmönster för kvalitet".

| Lager | Orakel | Verktyg | Införs i nod |
|---|---|---|---|
| Kärnan | matematik: invarianter | Hypothesis, `RuleBasedStateMachine`, mutmut (≥ 90 % i `ledger/` och `rules/`) | `karna/*`, `karna/tillstandsmaskin`, `grund/ci-grindar` |
| Regelverket | lagtexten | Gherkin på svenska som citerar paragrafen | `regelverk/*` |
| Integrationen | Fortnox | vcrpy, livekontrakt mot ett testbolag på begäran, differentialtest via SIE | `fortnox/*` |
| API och databas | specen och RLS | Schemathesis, pgTAP, Testcontainers | `data/*`, `api/grund` |
| Agenterna | märkt facit ur SIE-historiken | Inspect AI, kalibrering, adversariella fall, Langfuse | `agenter/*` |
| Helheten | Emil i skuggläge | jämförelse mot egen bokföring | `agenter/underlag-till-verifikation` |

Byggloopens granskare har ett eget prov: diffar med inplanterade fel och ett facit.
Det införs i `grund/granskarprov` och körs för hand, inte i grinden.

## Invarianter som alltid ska gälla i kärnan

- Debet = kredit per verifikation.
- Summan av alla saldon = 0.
- En låst period kan inte ändras.
- Original + rättelse ger samma saldo som att aldrig ha bokat.
- Kontantmetodens bokslut lämnar inga obetalda poster obokade.

## Grindar

`make gate` är samma lokalt, i Stop-hooken och i CI. CI är avstängd tills systemet
går att använda; då gäller den lokala grinden och Stop-hooken. Steg i dag:

1. `specgraf`: headrarna är giltiga, inga cykler, alla beroenden och kontextfiler finns.
2. `fortnox bara läsning`: ingen kod kan skriva till Fortnox (ADR 0018).
3. `drift`: all kod under `src/`, `tests/`, `tools/` hör till en nod, och varje byggd
   nod har sina filer och ett test som binder dess `.feature`.
4. `diffvakt` (på `bygg/<nod>`-grenar): bara nodens egna filer, bara status-raden i
   specen, ADR:er får bara läggas till.
5. `storleksbudget`: `CLAUDE.md` ≤ 100 rader, övriga kontextfiler ≤ 200.
6. `ruff`, `ruff format`, `pyright` (strict), `pytest`.

Noden `grund/ci-grindar` lägger till mutationspoäng, gitleaks och semgrep. Evals
kommer med `agenter/evals`. En grind läggs till av den nod som först behöver den.

## Produktion: förtroende förtjänas

Skuggläge först, sedan godkännande per förslag, sedan auto-godkännande bara för
kalibrerade, återkommande fall. Appen skriver aldrig till Fortnox (ADR 0018). Export
till SIE kräver alltid ett aktivt godkännande tills Emil ändrar det per tenant.
