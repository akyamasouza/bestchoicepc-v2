FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && uv pip install --system --no-cache . \
    && playwright install-deps chromium \
    && rm -rf /var/lib/apt/lists/*

COPY alembic.ini ./
COPY alembic ./alembic
COPY src ./src

ENV PYTHONPATH=/app/src

CMD ["uvicorn", "bestchoice.main:app", "--host", "0.0.0.0", "--port", "8000"]
