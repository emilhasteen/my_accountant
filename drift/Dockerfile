# The application, and the tools that run beside it on the server.
FROM python:3.13-slim AS packages
WORKDIR /app
RUN --mount=type=secret,id=ca,target=/run/ca.pem,required=false \
    if [ -s /run/ca.pem ]; then export PIP_CERT=/run/ca.pem; fi; \
    pip install --no-cache-dir --disable-pip-version-check uv==0.11.32
COPY pyproject.toml uv.lock ./
# The secret is only for building behind a proxy with a certificate of its own.
RUN --mount=type=secret,id=ca,target=/run/ca.pem,required=false \
    if [ -s /run/ca.pem ]; then export SSL_CERT_FILE=/run/ca.pem; fi; \
    uv sync --frozen --no-dev --no-cache --compile-bytecode

FROM python:3.13-slim
LABEL my_accountant=app
WORKDIR /app
COPY --from=packages /app/.venv .venv
COPY alembic.ini drift/kopia.py ./
COPY migrations migrations
COPY src src
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app/src PYTHONUNBUFFERED=1
USER nobody
CMD ["uvicorn", "--factory", "my_accountant.mcp.server:create", "--host", "0.0.0.0", "--port", "8000"]
