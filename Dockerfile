# ── Stage 1: Builder ──────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

# Build eszközök
RUN pip install --no-cache-dir wheel

# Függőség definíciók másolása (a pip install cache-eli, ha nem változott)
COPY pyproject.toml .
COPY README.md .

# Forrás másolása (pip install . igényli a src/ könyvtárat is)
COPY src/ src/

# Telepítés a /build/site-packages könyvtárba
RUN pip install --no-cache-dir --target /build/site-packages .


# ── Stage 2: Runtime ──────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

WORKDIR /app

# Rendszer szintű függőségek
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# Python csomagok áthozása a builder-ből
COPY --from=builder /build/site-packages /usr/local/lib/python3.11/site-packages/

# Alkalmazás kód
COPY src/ src/
COPY config/ config/
COPY README.md .

# Adat könyvtár
RUN mkdir -p /app/data/memory /app/data/logs /app/plugins

# Környezeti változók
ENV FRANZ_DIR=/app/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app

# Nem-root felhasználó a biztonságért
RUN groupadd -r franz && useradd -r -g franz -d /app -s /bin/bash franz \
    && chown -R franz:franz /app
USER franz

VOLUME ["/app/data"]

ENTRYPOINT ["python", "-m", "src.cli"]
