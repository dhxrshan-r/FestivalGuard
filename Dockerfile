# Stage 1: Build React production frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI + YOLOv8 + OpenCV runtime (Hugging Face Spaces & Docker compatible)
FROM python:3.10-slim AS runtime

RUN useradd -m -u 1000 user

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PORT=7860 \
    YOLO_CONFIG_DIR=/app/models/.ultralytics

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
# Install CPU-only PyTorch first to keep the container image compact, then remaining deps
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY --chown=1000:1000 api/ ./api/
COPY --chown=1000:1000 core/ ./core/
COPY --chown=1000:1000 db/ ./db/
COPY --chown=1000:1000 detection/ ./detection/
COPY --chown=1000:1000 utils/ ./utils/
COPY --chown=1000:1000 dashboard/ ./dashboard/
COPY --chown=1000:1000 migrations/ ./migrations/
COPY --chown=1000:1000 alembic.ini config.py app.py ./
COPY --chown=1000:1000 sample_videos/ ./sample_videos/
COPY --chown=1000:1000 models/ ./models/
COPY --chown=1000:1000 --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN mkdir -p data models outputs/snapshots outputs/clips outputs/reports outputs/video_cache \
    && chown -R 1000:1000 /app

USER 1000

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD sh -c 'curl -fsS "http://127.0.0.1:${PORT:-7860}/healthz" || exit 1'

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
