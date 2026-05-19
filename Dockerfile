FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TAP_DOCS_MCP_TRANSPORT=streamable-http \
    HOST=0.0.0.0 \
    PORT=8000

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN pip install .

EXPOSE 8000

CMD ["tap-docs-mcp"]
