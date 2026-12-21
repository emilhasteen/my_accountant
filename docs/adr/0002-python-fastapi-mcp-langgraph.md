# 0002: En kodbas i Python

Status: accepterad

## Sammanhang

Appen behöver ett API, ett AI-gränssnitt och agentgrafer som kan pausa i dagar
på ett godkännande. Kärnan ska vara enkel att testa egenskapsbaserat.

## Beslut

- Python 3.12+, beroenden och körning med uv.
- FastAPI och Pydantic för API och alla gränssnittsmodeller.
- En MCP-server (FastMCP på MCP Python SDK) som AI-gränssnitt.
- LangGraph för agentgrafer, med checkpoints i Postgres och `interrupt()` för
  mänskligt godkännande.
- Kodkvalitet: ruff, pyright i strict-läge.
- Inte Temporal från start. LangGraph-checkpoints och en outbox-tabell räcker
  tills volymen kräver mer.

## Konsekvenser

- Ett språk i hela kedjan, en testsvit, en typkontroll.
- Pydantic AI är alternativet om LangGraph blir för tungt; dess grafstöd är yngre.
