# ASSET AI — single Docker container (works on Render free tier and any
# Docker PaaS). FastAPI backend on 127.0.0.1:8000 (internal) + Next.js web
# on 0.0.0.0:$PORT (the platform-assigned public port; 7860 fallback).

# ---------- Stage 1: build the Next.js standalone bundle ----------
FROM node:22-bookworm-slim AS web-builder
WORKDIR /build
ENV NEXT_TELEMETRY_DISABLED=1
# Where the web server finds the API. Standalone output serializes this at
# build time, so it must be set here (and kept identical in the runtime image).
ENV API_BASE_URL=http://127.0.0.1:8000
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ ./
RUN npm run build \
 && cp -r public .next/standalone/ \
 && cp -r .next/static .next/standalone/.next/

# ---------- Stage 2: runtime — Python API + grafted Node for the web ----------
FROM python:3.12-slim-bookworm AS runtime

# Graft the full Node.js toolchain from the builder into this Debian image.
COPY --from=web-builder /usr/local /usr/local

ENV PORT=7860 \
    HOSTNAME=0.0.0.0 \
    API_BASE_URL=http://127.0.0.1:8000 \
    NEXT_TELEMETRY_DISABLED=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
# API dependencies first so code edits don't invalidate the pip layer.
COPY apps/api/requirements/ /app/apps/api/requirements/
WORKDIR /app/apps/api
RUN pip install --no-cache-dir -r requirements/base.txt

WORKDIR /app
COPY apps/api/ /app/apps/api/
COPY --from=web-builder /build/.next/standalone /app/apps/web
COPY docker/space/start.sh /app/start.sh

# HF Spaces runs containers as UID 1000 — make everything writable up front.
RUN useradd --uid 1000 asset \
 && chown -R asset:asset /app \
 && chmod +x /app/start.sh

USER asset
WORKDIR /app/apps/api
CMD ["/app/start.sh"]
