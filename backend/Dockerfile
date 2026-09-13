# ==============================================================================
# NL2PCB Backend & Worker Container (Python 3.11)
# Supports both CPU and CUDA GPU execution environments
# ==============================================================================
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend /app/backend
COPY pipeline /app/pipeline
COPY checkpoints /app/checkpoints
COPY data /app/data
COPY run_pipeline.py /app/run_pipeline.py

RUN mkdir -p /app/backend/data /app/jobs /app/data/circuits /app/data/placements /app/data/rendered /app/data/simulation

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
