---
id: mcp/bokfor-som-verifikation
titel: Bokför ett nytt underlag som en tidigare verifikation
status: utkast
beroenden: [mcp/forslagsverktyg, karna/moms, karna/mallkontering, minne/bokforingsmallar]
äger:
  - src/my_accountant/mcp/like_voucher.py
  - src/my_accountant/ledger/like_voucher.py
  - tests/mcp/test_like_voucher.py
  - tests/ledger/test_like_voucher.py
kontext: [docs/adr/0007-minne-per-tenant.md, regelverk/README.md, docs/ordlista.md]
ensam: false
---

# Bokför som verifikation X

## Mål

Emil säger "bokför det här kvittot som verifikation A123". Verktyget kopierar
konton, momskoder och kostnadsställe från referensverifikationen och tar belopp,
datum och leverantör från det nya underlaget. Kärnan flaggar det som inte
stämmer. Resultatet är ett förslag med konteringen i chatten, inte en
bokföring. Det godkända blir en SIE-fil som Emil läser in (ADR 0020).

## Checklista

- Vem: Emil via Claude, och agenten när den hittar en liknande verifikation.
- Startar: verktyget `bokfor_som(underlag, referens)`.
- Bolagsformer och bokföringsmetod: alla; momsen följer räkenskapsårets metod.
- Lagregler: moms enligt `regelverk/moms.md`; BFL 5 kap. 11 § för spåret.
- Oåterkalleligt: inget här. Förslaget går genom vanligt godkännande.
- Test: scenarierna; kopplingen till referensen syns i revisionsspåret.

## Gränssnitt

- Kärnfunktion `draft_like(reference: Voucher, source: ExtractedSource) -> Proposal`:
  rader och konton från referensen, belopp fördelade i samma proportioner som i
  referensen, moms räknad av kärnan, aldrig kopierad.
- `ExtractedSource` är typen ur `karna/mallkontering`.
- Avvikelser blir varningar i förslaget: annan momssats, omvänd skattskyldighet
  på det ena men inte det andra, annan valuta, annan leverantör, och referens
  från ett annat räkenskapsår med annan kontoplan.
- Förslaget sparar `reference_voucher_id` i underlaget och revisionsspåret.
- Efter godkännande erbjuds Emil att spara kopplingen som en leverantörsmall
  (`minne/bokforingsmallar`).

## Öppna frågor

1. Om referensen har flera kostnadsrader: A) fördela i samma proportioner
   (rekommenderas), B) fråga Emil om varje rad.
2. Får referensen komma från en annan tenant? Rekommendation: nej, aldrig.
