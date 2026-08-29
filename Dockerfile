# ── Étape de build : résolution des dépendances avec uv ──
FROM python:3.11-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.8.17 /uv /usr/local/bin/uv

WORKDIR /app

# Les dépendances d'abord, pour profiter du cache de couches
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --no-dev --frozen --no-install-project

# ── Étape d'exécution ──
FROM python:3.11-slim

# Certificats à jour pour les connexions IMAP SSL et le webhook Discord
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STATE_FILE=/app/data/state.json

COPY src/ ./src/

# L'état persistant vit dans un volume
RUN mkdir -p /app/data \
    && useradd --create-home --uid 1000 monitor \
    && chown -R monitor:monitor /app
USER monitor

VOLUME ["/app/data"]

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "src.monitor"]
