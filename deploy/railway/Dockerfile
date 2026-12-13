FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RME_PLANNER_HOST=0.0.0.0

WORKDIR /app
COPY . /app

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements-railway.txt

EXPOSE 8776
CMD ["sh", "-c", "python -m core.world_generator.planner_database_server --root /app/runtime --host 0.0.0.0 --port ${PORT:-8776}"]
