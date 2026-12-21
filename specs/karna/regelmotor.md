---
id: karna/regelmotor
titel: Regelpaket med versionerade regelparametrar
status: utkast
beroenden: [regelverk/bokforingslagen, karna/perioder]
äger:
  - src/my_accountant/rules/**
  - tests/rules/**
kontext: [regelverk/README.md, docs/adr/0004-regelverk-som-versionerad-data.md]
ensam: true
---

# Regelmotorn

## Mål

Regelparametrar (deadlines, senareläggning, kontantmetodens gräns) läses från ett
versionerat regelpaket, inte från konstanter i koden. Kärnan frågar regelmotorn,
till exempel "senaste bokföringsdag för den här händelsen".

## Checklista

- Vem: kärnan och deadline-bevakningen.
- Startar: vid varje bokföring och varje natt för bevakning.
- Bolagsformer och bokföringsmetod: styr vilka regler som gäller.
- Lagregler: allt i `regelverk/bokforingslagen.md` med parametrar.
- Oåterkalleligt: inget.
- Test: varje parameter i regelfilen finns i regelpaketet, och tvärtom.

## Öppna frågor

1. Format för regelpaketet? A) TOML i `src/my_accountant/rules/packages/`
   (rekommenderas), B) Python-moduler, C) tabeller i databasen.
2. Hur räknas "arbetsdag"? A) helgfria vardagar enligt svensk kalender, beräknat
   i koden (rekommenderas), B) kalender som data i regelpaketet.
