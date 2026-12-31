---
id: data/schema
titel: Postgres med RLS, kopia av Fortnox och kö för SIE-export
status: byggd
beroenden: [karna/rattelse, karna/perioder]
äger:
  - src/my_accountant/db/**
  - migrations/env.py
  - migrations/script.py.mako
  - migrations/versions/0001_kopia.py
  - alembic.ini
  - tests/db/**
kontext:
  - docs/adr/0003-postgres-rls-per-tenant.md
  - docs/adr/0008-egen-postgres-i-sverige.md
  - docs/adr/0009-fortnox-ar-master.md
  - docs/ordlista.md
ensam: true
---

# Databasen

## Mål

En kopia av bokföringen i Fortnox och en kö med godkända verifikationer som
väntar på SIE-export. Inget skickas från kön till Fortnox (ADR 0018).
Fortnox är master: bara hämtningen skriver i kopian, och den kan alltid byggas om.
Varje tabell har `tenant_id` och RLS-policy.

## Checklista

- Vem: hämtningen (`fortnox/hamtning`) skriver kopian och bekräftar det
  som har kommit fram, exporten (`fortnox/sie-export`) läser kön, och resten av appen läser.
- Startar: varje hämtning, läsning och köad verifikation.
- Bolagsformer: AB och enskild firma.
- Bokföringsmetod: kolumnen kommer med `karna/bokforingsmetod`.
- Lagregler: BFL 5 kap. 11 § (behandlingshistorik: vem och när på varje rad i kön).
  Arkiveringen av bokföringen sker i Fortnox.
- Oåterkalleligt: migreringar i produktion. Noden kör dem bara mot testdatabaser.
- Test: scenarierna mot riktig Postgres i Testcontainers, med appens roller och aldrig
  en superuser. Egenskapstest: slumpade verifikationer är likadana efter att ha
  sparats och lästs, och en upprepad hämtning ändrar ingenting.

## Gränssnitt

- Roller: `app` läser kopian och skriver i kön. `sync` skriver i kopian. Ingen av dem
  har `BYPASSRLS`, och databasen nekar `app` att skriva i kopian.
- `tenant_session(engine, tenant_id)`: en transaktion där RLS bara visar bolagets
  rader. Utan den syns inga rader. Tenant kommer från den autentiserade sessionen.
- `VoucherNumber(series, number)`: satt av Fortnox, till exempel `A12`, `L5` eller
  `D4`. `parse("A12")` och `str`. Unikt per bolag och räkenskapsår.
- `FetchedVoucher`: `financial_year`, `number`, `booking_date`, `description`, `rows`.
  Den får sakna motpart och underlag, för kopian återger det som står i Fortnox. En
  verifikation som inte balanserar avvisas som ett fel i hämtningen.
- `LedgerCopy`:
  - `save(snapshot)`: räkenskapsår, `locked_through` (låst till och med) och
    verifikationer, i en transaktion. Samma innehåll igen ändrar ingenting. Har en
    verifikation ändrats i Fortnox gäller den nya, och den tidigare sparas som historik.
    Åren är alltid alla år i Fortnox. Med `complete=True` är även verifikationerna alla,
    och de som saknas försvinner ur kopian men finns kvar i historiken.
  - `financial_years()`, `vouchers(financial_year)`, `find(financial_year, number)`,
    `history(financial_year, number)`, `locked_through()` och `last_fetched_at()`.
  - `balances(financial_year)`: summan av årets verifikationer. Ingående balanser
    ingår inte (`fortnox/hamtning`).
- `Outbox`:
  - `queue(voucher, approved_by) -> OutboxEntry`: bara en giltig `Voucher` ur kärnan.
    Ligger bokföringsdagen i en låst period eller utanför räkenskapsåren avvisas den.
  - `confirm(entry_id, number)`: den har hittats i Fortnox efter Emils inläsning. Kan bara göras en gång.
  - `pending()`: köade och ännu inte hämtade. De ingår aldrig i kopians saldon.
- Antagande: Fortnox ger aldrig ut ett använt nummer igen inom samma räkenskapsår och
  serie. Annars kan `pending()` släppa en verifikation innan den har hämtats, och
  `confirm` neka dess nummer. Att verifiera i `fortnox/sie-export`.
- Belopp är `bigint` i öre.

## Egna migreringar i andra noder

En nod som behöver tabeller äger sin migrering, `migrations/versions/*_<nod>.py`, och
har `ensam: true`. Hjälpfunktionen `tenant_table` i `db/` skapar en tabell med
`tenant_id` och RLS-policy.

## Utanför

- Tabeller för ärenden (`minne/arenden`), kalendern (`mcp/kalender`), förslag och
  godkännanden (`mcp/forslagsverktyg`) och användare med roller (`api/grund`).
- Anropen till Fortnox (`fortnox/hamtning`) och exporten (`fortnox/sie-export`).
- Drift, säkerhetskopior och val av leverantör i Sverige.
- pgTAP-tester för varje tabell (`data/rls-tester`).
