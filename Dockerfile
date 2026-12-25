FROM python:3.13-slim

# Packages can come from a mirror: docker compose reads PIP_INDEX_URL from .env.
ARG PIP_INDEX_URL=https://pypi.org/simple

WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
RUN pip install --no-cache-dir --index-url "$PIP_INDEX_URL" .
COPY examples ./examples

ENV PYTHONUNBUFFERED=1
RUN useradd --no-create-home metriglot
USER metriglot
EXPOSE 8000
ENTRYPOINT ["metriglot"]
