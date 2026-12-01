# One container: the React UI is built first, then served by the FastAPI app.

# Stage 1: build the web UI
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# Stage 2: the Python app
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DMB_ROOT=/app
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .

COPY config ./config
COPY data/catalog/products.json data/catalog/vocab.json ./data/catalog/
COPY data/testset ./data/testset
COPY data/results ./data/results
COPY --from=web /web/dist ./web/dist

RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

# Render sets PORT (10000 by default); dmb serve binds 0.0.0.0 on it
EXPOSE 10000
CMD ["dmb", "serve"]
