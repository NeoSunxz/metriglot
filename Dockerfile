# Example files are copied with "cp" and given fresh permissions. A plain COPY keeps those of the
# computer that builds, and on some NAS systems nobody but root can then read them.

FROM postgres:16 AS db
RUN --mount=type=bind,source=examples/retail,target=/mnt \
    cp /mnt/seed.sql /docker-entrypoint-initdb.d/ && chmod 644 /docker-entrypoint-initdb.d/seed.sql

FROM node:22-slim AS frontend
ARG NPM_REGISTRY=https://registry.npmjs.org
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund --registry "$NPM_REGISTRY"
COPY frontend ./
RUN npm run build

FROM python:3.13-slim AS app

# Packages can come from a mirror: docker compose reads PIP_INDEX_URL from .env.
ARG PIP_INDEX_URL=https://pypi.org/simple

WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
COPY --from=frontend /build/src/metriglot/app ./src/metriglot/app
RUN pip install --no-cache-dir --index-url "$PIP_INDEX_URL" .
RUN --mount=type=bind,source=examples,target=/mnt cp -r /mnt examples && chmod -R a+rX examples

ENV PYTHONUNBUFFERED=1
RUN useradd --no-create-home metriglot
USER metriglot
EXPOSE 8000
CMD ["metriglot", "--help"]
