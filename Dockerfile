# Image unique utilisée par deux services : « app » (Streamlit) et « auth » (FastAPI).
# Les ressources front (GrapesJS, @zxing/browser, polices) sont déjà construites dans static/
# (reconstruction : cd frontend && npm ci && npm run build).
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    APP_ENV=production \
    DATA_DIR=/app/data \
    GENERATED_DIR=/app/generated

RUN apt-get update && apt-get install -y --no-install-recommends \
        fonts-dejavu-core fonts-liberation fonts-noto-core curl tini sqlite3 libatomic1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt \
    && python -m playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

COPY --chown=root:root . .
RUN rm -rf data generated .git .pytest_cache tests/__pycache__ frontend/node_modules \
    && mkdir -p /app/data /app/generated \
    && chown -R app:app /app/data /app/generated \
    && chmod -R a+rX /ms-playwright

# Aucune donnée de démonstration n'est créée dans l'image.
USER app
VOLUME ["/app/data", "/app/generated"]
EXPOSE 8501 8000
ENTRYPOINT ["/usr/bin/tini", "--"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8501/_stcore/health || exit 1
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
