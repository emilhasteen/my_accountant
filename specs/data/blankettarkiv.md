---
id: data/blankettarkiv
titel: Kompetensarkiv för blanketter i databasen
status: klar för bygg
beroenden: [data/schema, karna/blankettregler]
äger:
  - src/my_accountant/memory/form_archive.py
  - migrations/versions/*_blankettarkiv.py
  - tests/memory/test_form_archive.py
kontext: [docs/adr/0011-blankettkompetens-i-databasen.md, docs/adr/0003-postgres-rls-per-tenant.md]
ensam: true
---

# Blankettarkivet

## Mål

Allt Emil och Claude har kommit fram till om blanketter sparas i databasen, versionerat
och gemensamt för alla bolag. Inget skrivs över, så det går att se vad som gällde när en
viss blankett fylldes i.

## Checklista

- Vem: `mcp/blankettkompetens` skriver, `mcp/blanketter` läser.
- Startar: ett sparat förslag eller en läsning.
- Bolagsformer: AB och enskild firma, enligt varje blankett.
- Bokföringsmetod: berörs inte.
- Lagregler: inga egna; källan sparas med varje definition.
- Oåterkalleligt: inget. En version kan ersättas av en ny eller dras tillbaka.
- Test: scenarierna mot riktig Postgres, plus egenskapstest: ett arkiv som exporteras
  och läses in igen är likadant.

## Gränssnitt

- Tabellerna ligger i databasschemat `kompetens`. De har inget `tenant_id`, för innehållet
  är lika för alla bolag. Rollen `app` får `SELECT` och `INSERT`, aldrig `UPDATE` eller
  `DELETE`. Rollen `sync` når dem inte.
- `FormArchive`:
  - `propose(definition, reasoning) -> FormProposal`: prövar definitionen med kärnans
    `check` och sparar förslaget med resonemanget. Ett förslag används aldrig vid ifyllande.
  - `save(proposal_id, approved_by) -> Version`: prövar igen mot arkivet som det är nu och
    sparar exakt det föreslagna. Har fältet ändrats sedan förslaget blir felet `STALE`.
    En ny definition med samma `valid_from` som en gällande ersätter den, även om
    `valid_to` skiljer sig. Så förlängs ett fält när nästa års värde finns, och så avslutas
    ett fält som ska byta innebörd. Överlappar den någon annan definition av fältet blir
    felet `OVERLAPPING_VALIDITY`.
  - `withdraw(key, version, reason, approved_by)`: versionen slutar gälla men finns kvar.
    Den version som den ersatte börjar inte gälla igen. Ska den det föreslås den på nytt.
  - `definition(key, period)`, `form(code, period)`, `history(key)` och `gaps(code)`.
  - `snapshot() -> Archive`: allt som gäller just nu som kärnans `Archive`, med blanketter,
    fält och skatteparametrar. `karna/blanketter` räknar med den.
  - `at(moment)`: arkivet som det såg ut då, så att en gammal blankett kan räknas om.
  - `export()` och `load(file)`: hela arkivet med historik som JSON.
- Blanketter, fält och skatteparametrar sparas på samma sätt.
- En period som ingen har kontrollerat ger felet `NOT_VERIFIED`, aldrig förra årets regel.

## Utanför

- Bolagets svar och bedömningar (`mcp/blanketter`).
- Att spara Skatteverkets PDF:er. Källan anges med namn, utgåva och punkt eller sida.
- Övriga lagregler. De ligger i `regelverk/`.
