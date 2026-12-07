FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app
COPY data /app/data

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1
ENV DATABASE_URL=postgresql+asyncpg://datapilot:datapilot@postgres:5432/datapilot
ENV SANDBOX_MODE=docker
ENV SANDBOX_ROOT=/sandbox/runs
ENV DATA_DIR=/app/data
ENV ENABLE_RAG=false
ENV DEMO_MESSAGE_DELAY_MS=550
ENV MAX_MESSAGES=12
ENV CORS_ORIGINS=http://localhost:5173,http://localhost:8080

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
