# Headless RME Alpha AI services: MCP, procedural planning and reference learning.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RME_DOCKER=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libxkbcommon0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

RUN useradd --create-home --uid 10001 rme \
    && mkdir -p /app/exports/reference_learning \
    && chown -R rme:rme /app
USER rme

ENTRYPOINT ["python", "mcp_server.py"]
CMD ["--stdio"]
