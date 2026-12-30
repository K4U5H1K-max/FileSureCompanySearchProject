# Multi-stage production Dockerfile for FileSure Company Search backend (Approach B)
# Build from repository root:
#   docker build -f backend/Dockerfile -t filesure-search-backend:latest .

# --- Stage 1: Build & verify versioned immutable SQLite artifact ---
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/app ./backend/app
COPY backend/scripts ./backend/scripts
COPY data/companies.csv ./data/companies.csv

# Compile versioned immutable .db artifact + manifest.json and run integrity/channel checks
RUN python -m backend.scripts.build_index --csv data/companies.csv --out backend/artifacts \
    && python -m backend.scripts.eval_ranking

# --- Stage 2: Minimal non-root read-only runtime container ---
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FILESURE_ARTIFACTS_DIR=/app/artifacts \
    FILESURE_RATE_LIMIT_PER_MIN=120 \
    FILESURE_CORS_ORIGINS=*

# Non-root runtime user
RUN groupadd --system filesure && useradd --system --gid filesure --no-create-home filesure

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir fastapi uvicorn[standard] pydantic pydantic-settings \
    && rm -f backend/requirements.txt

COPY --chown=root:root backend/app ./backend/app
# Immutable versioned .db + manifest.json owned by root, readable (0444) by non-root user
COPY --from=builder --chown=root:root /build/backend/artifacts ./artifacts
RUN chmod 0555 /app/artifacts && chmod 0444 /app/artifacts/*

USER filesure

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=3)"

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
