# 0010: Mallar skapas också ur instruktioner

Status: föreslagen
Kompletterar: 0007

## Sammanhang

Enligt [ADR 0007](0007-minne-per-tenant.md) skapas en bokföringsmall ur upprepade
godkännanden. Säger Emil uttryckligen hur ett underlag ska konteras, till exempel "33 %
verkstaden, resten privat", behöver appen inte vänta på fler exempel.

## Beslut

1. En enda instruktion räcker för en mall, om Emil svarar att den gäller framöver.
2. Utan instruktion krävs 3 likadana verifikationer i rad innan en mall föreslås.
3. En avvikelse ändrar aldrig en mall tyst. Emil avgör om den är ett undantag eller en
   ny version.
4. En mall kan fördela ett underlag på flera konton. Kärnan räknar, aldrig en LLM.

## Konsekvenser

- Varje instruktion sparas ordagrant, så att det går att se var en mall kommer ifrån.
- En mall ger alltid ett förslag. Godkännandet är oförändrat.
