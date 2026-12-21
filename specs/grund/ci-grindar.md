---
id: grund/ci-grindar
titel: Fler CI-grindar: mutationspoäng, hemligheter och statisk analys
status: klar för bygg
beroenden: [grund/byggloop]
äger:
  - .github/workflows/sakerhet.yml
  - tools/byggloop/mutation.py
  - tests/tools/test_ci_grindar.py
kontext: [docs/verifiering.md, docs/adr/0005-verifiering-i-lager.md]
ensam: false
---

# Fler CI-grindar

## Mål

Grinden fäller en PR som läcker en hemlighet, har ett känt säkerhetsmönster eller
sänker mutationspoängen i kärnan under 90 %.

## Checklista

- Vem: CI på varje PR.
- Startar: `pull_request`, `merge_group`.
- Bolagsformer och bokföringsmetod: berörs inte.
- Lagregler: inga.
- Oåterkalleligt: inget.
- Test: `tests/tools/test_ci_grindar.py` binder `ci-grindar.feature`.
  Mutationssteget testas mot en liten fixtur, inte mot hela kärnan.

## Gränssnitt

- `tools/byggloop/mutation.py`: läser mutmuts resultat och fäller under tröskeln.
  Tröskeln och katalogerna (`src/my_accountant/ledger/`, `src/my_accountant/rules/`)
  är konstanter i modulen.
- `.github/workflows/sakerhet.yml`: gitleaks och semgrep.
- Mutationssteget hoppas över tills `src/my_accountant/ledger/` finns.

## Utanför

- Evals. De kommer med `agenter/evals`.
