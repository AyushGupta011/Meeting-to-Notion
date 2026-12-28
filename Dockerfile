FROM python:3.11-slim

# System deps for audio processing
ENV DEBIAN_FRONTEND=noninteractive
# We skip the sed mirror switch unless you are behind a specific regional firewall
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsndfile1 \
    curl \
    ca-certificates \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps (layer cached unless requirements.txt changes)
COPY requirements.txt .
RUN pip install -U pip setuptools wheel
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY . .

# Non-root user + create volume mount-point dirs owned by appuser
RUN useradd -m appuser \
    && mkdir -p /tmp/meeting_recordings \
    && chown -R appuser:appuser /app /tmp
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD sh -c 'curl -f "http://localhost:${PORT:-8000}/health" || exit 1'

CMD ["sh", "-c", "uvicorn src.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-1}"]