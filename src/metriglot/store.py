"""Drafts and published versions, kept in PostgreSQL apart from the business data."""

from __future__ import annotations

from contextlib import contextmanager

import psycopg
from psycopg.types.json import Jsonb

from .i18n import MetriglotError

SETUP = """
CREATE SCHEMA IF NOT EXISTS metriglot;
CREATE TABLE IF NOT EXISTS metriglot.versions (
  model_id text NOT NULL,
  version int NOT NULL,
  model jsonb NOT NULL,
  note text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (model_id, version)
);
CREATE TABLE IF NOT EXISTS metriglot.drafts (
  model_id text PRIMARY KEY,
  document jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);
"""


class Store:
    def __init__(self, dsn: str, model_id: str, initial: dict) -> None:
        self.dsn, self.model_id = dsn, model_id
        with self._connect() as conn:
            conn.execute(SETUP)
            conn.execute(
                "INSERT INTO metriglot.versions (model_id, version, model, note)"
                " VALUES (%s, 1, %s, '') ON CONFLICT DO NOTHING",
                [model_id, Jsonb(initial)],
            )

    @contextmanager
    def _connect(self):
        try:
            with psycopg.connect(self.dsn, connect_timeout=10) as conn:
                yield conn
        except psycopg.Error as e:
            raise MetriglotError("DATABASE_ERROR", sqlstate=e.sqlstate or "connection") from e

    def versions(self) -> list[dict]:
        """Newest first. The first one is in use."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT version, note, created_at FROM metriglot.versions"
                " WHERE model_id = %s ORDER BY version DESC",
                [self.model_id],
            ).fetchall()
        return [{"version": v, "note": n, "created_at": at.isoformat()} for v, n, at in rows]

    def get(self, version: int | None = None) -> dict:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT model FROM metriglot.versions WHERE model_id = %s"
                " AND (%s::int IS NULL OR version = %s) ORDER BY version DESC LIMIT 1",
                [self.model_id, version, version],
            ).fetchone()
        if row is None:
            raise MetriglotError("VERSION_NOT_FOUND", version=version or 1)
        return row[0]

    def draft(self) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT document FROM metriglot.drafts WHERE model_id = %s", [self.model_id]
            ).fetchone()
        return row[0] if row else None

    def save_draft(self, document: dict) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO metriglot.drafts (model_id, document) VALUES (%s, %s)"
                " ON CONFLICT (model_id) DO UPDATE"
                " SET document = excluded.document, updated_at = now()",
                [self.model_id, Jsonb(document)],
            )

    def publish(self, model: dict, note: str) -> None:
        """Add a version. Two publishes at once cannot get the same number."""
        with self._connect() as conn:
            conn.execute("LOCK TABLE metriglot.versions IN SHARE ROW EXCLUSIVE MODE")
            conn.execute(
                "INSERT INTO metriglot.versions (model_id, version, model, note)"
                " SELECT %s, coalesce(max(version), 0) + 1, %s, %s"
                " FROM metriglot.versions WHERE model_id = %s",
                [self.model_id, Jsonb(model), note, self.model_id],
            )
