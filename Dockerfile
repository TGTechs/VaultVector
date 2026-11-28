# VaultVector FastAPI Backend
FROM python:3.11-slim

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    libpq-dev \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Install Python dependencies
COPY pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir -e ".[all]"

# Install additional production dependencies
RUN pip install --no-cache-dir \
    psycopg2-binary \
    redis \
    celery \
    minio \
    python-multipart \
    email-validator \
    prometheus-client \
    structlog

# Copy application code
COPY src/ ./src/
COPY configs/ ./configs/
COPY sql/ ./sql/

# Create non-root user
RUN useradd -m -u 1000 appuser && \
    chown -R appuser:appuser /app
USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/api/health || exit 1

# Run application
CMD ["uvicorn", "vaultvector.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]