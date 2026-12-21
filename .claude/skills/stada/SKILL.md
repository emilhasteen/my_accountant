---
name: stada
description: Städar byggkontexten i my_accountant. Läser CLAUDE.md, docs/, regelverk/ och specs/ och föreslår rättelser där två filer säger emot varandra. Använd när Emil skriver /stada, eller ungefär var tionde byggd nod.
disable-model-invocation: true
---

# /stada

Rättar motsägelser i kontexten. Skriver ingen kod och bygger inget.

1. Läs `CLAUDE.md`, `docs/**/*.md`, `regelverk/**/*.md` och alla specar.
2. Leta efter:
   - två filer som säger olika saker om samma regel, term eller sökväg,
   - termer som inte följer `docs/ordlista.md`,
   - specar som beskriver historik ("tidigare gjorde vi X") i stället för nuläge,
   - ADR:er som motsäger ett nyare beslut utan att vara markerade `ersatt`,
   - filer nära storleksbudgeten (CLAUDE.md 100 rader, övriga 200),
   - `idé`- och `utkast`-noder som är dubbletter av varandra.
3. Visa fynden för Emil som en numrerad lista med ett förslag per fynd och fråga
   vilka som ska göras (svar med nummer).
4. Gör de valda ändringarna på grenen `stada/<datum>` och öppna en PR. En ADR
   ändras inte: skriv en ny som ersätter den.
5. Kör `make gate` innan PR:en.
