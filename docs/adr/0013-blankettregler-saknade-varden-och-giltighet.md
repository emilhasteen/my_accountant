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
2. Indata utan antal månader räknas som ett beskattningsår på tolv månader, så att
   räkneexempel inte behöver ange det. Den som fyller i en blankett anger alltid årets längd.
3. Parametrarna måste täcka fältets hela giltighet. Ett fält utan slutperiod kräver därför
   en parameter utan slutperiod. Fält med årsvärden, som statslåneräntan, får ett slutår
   eller prövas om när nästa års värde finns.
4. Har en parameter två olika värden för samma period väljs inget av dem.
5. Kan ett räkneexempel inte räknas ut blir felet `EXAMPLE_MISMATCH` med orsaken i texten.
6. Alla regler behöver ett räkneexempel, även en som bara hämtar ett annat fält.

## Konsekvenser

- `karna/blanketter` måste alltid sätta `Inputs.year_months`.
- Punkt 3 gör att en årlig parameter inte kan användas i ett fält som gäller tills vidare.
