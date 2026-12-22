# 0013: Blankettregler räknar aldrig med ett gissat värde

Status: föreslagen
Kompletterar: 0011

## Sammanhang

Specen `karna/blankettregler` säger inte vad kärnan gör när ett värde saknas, hur
parametrarnas giltighet jämförs med ett fält utan slutperiod eller vad ett räkneexempel
får utelämna.

## Beslut

1. Ett fält, en parameter eller ett svar som saknas ger felet `MISSING_VALUE`, aldrig noll.
   Ett kontointervall utan konton i indata summerar däremot till noll.
2. Antalet månader i beskattningsåret antas aldrig. En regel som läser det utan värde ger
   `MISSING_VALUE`. Endast prövningen av ett räkneexempel räknar ett exempel utan månader
   som ett beskattningsår på tolv månader.
3. Parametrarna måste täcka fältets hela giltighet. Ett fält utan slutperiod kräver därför
   en parameter utan slutperiod. Fält med årsvärden, som statslåneräntan, får ett slutår
   eller prövas om när nästa års värde finns.
4. Har en parameter två olika värden för samma period väljs inget av dem. Prövningen ger då
   `UNKNOWN_PARAMETER` för fält som gäller den perioden.
5. Kan ett räkneexempel inte räknas ut blir felet `EXAMPLE_MISMATCH` med orsaken i texten.
6. Alla regler behöver ett räkneexempel, även en som bara hämtar ett annat fält.

## Konsekvenser

- `karna/blanketter` sätter `Inputs.year_months` ur räkenskapsåret. Glöms det blir fältet
  ett fel i stället för ett belopp för ett tolvmånadersår.
- Punkt 3 gör att en årlig parameter inte kan användas i ett fält som gäller tills vidare.
