"""Drafts, versions, access keys and the query log, kept in PostgreSQL apart from the data."""

from __future__ import annotations

import hashlib
import secrets
from contextlib import contextmanager

import psycopg
from psycopg.types.json import Jsonb

from .i18n import MetriglotError

LOG_ROWS = 10_000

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
CREATE TABLE IF NOT EXISTS metriglot.keys (
  id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_id text NOT NULL,
  name text NOT NULL,
  login text NOT NULL,
  hash text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  used_at timestamptz
);
CREATE TABLE IF NOT EXISTS metriglot.queries (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_id text NOT NULL,
  at timestamptz NOT NULL DEFAULT now(),
  source text NOT NULL,
  who text,
  login text NOT NULL,
  question text,
  request jsonb,
  sql text,
  error text,
  rows int,
  ms int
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

    # --- access keys for AI agents -----------------------------------------------------------

    def keys(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, login, created_at, used_at FROM metriglot.keys"
                " WHERE model_id = %s ORDER BY id DESC",
                [self.model_id],
            ).fetchall()
        return [
            {"id": i, "name": name, "login": login}
            | {"created_at": created.isoformat(), "used_at": used and used.isoformat()}
            for i, name, login, created, used in rows
        ]

    def create_key(self, name: str, login: str) -> str:
        """The key is returned once. Only its hash is stored."""
        key = f"mgl_{secrets.token_urlsafe(32)}"
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO metriglot.keys (model_id, name, login, hash) VALUES (%s, %s, %s, %s)",
                [self.model_id, name, login, _hash(key)],
            )
        return key

    def delete_key(self, key_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM metriglot.keys WHERE model_id = %s AND id = %s",
                [self.model_id, key_id],
            )

    def find_key(self, key: str) -> tuple[str, str] | None:
        """The name and database login of a valid key."""
        with self._connect() as conn:
            return conn.execute(
                "UPDATE metriglot.keys SET used_at = now() WHERE model_id = %s AND hash = %s"
                " RETURNING name, login",
                [self.model_id, _hash(key)],
            ).fetchone()

    # --- query log -----------------------------------------------------------------------------

    def log(self, entry: dict) -> None:
        columns = ("source", "who", "login", "question", "request", "sql", "error", "rows", "ms")
        values = [entry.get(c) for c in columns]
        values[4] = Jsonb(values[4]) if values[4] else None
        with self._connect() as conn:
            row = conn.execute(
                "INSERT INTO metriglot.queries (model_id, source, who, login, question, request,"
                " sql, error, rows, ms) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " RETURNING id",
                [self.model_id, *values],
            ).fetchone()
            conn.execute("DELETE FROM metriglot.queries WHERE id <= %s", [row[0] - LOG_ROWS])

    def logged(self, limit: int = 200) -> list[dict]:
        names = ("at", "source", "who", "login", "question", "request", "sql", "error")
        names += ("rows", "ms")
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {', '.join(names)} FROM metriglot.queries"
                " WHERE model_id = %s ORDER BY id DESC LIMIT %s",
                [self.model_id, limit],
            ).fetchall()
        return [dict(zip(names, (r[0].isoformat(), *r[1:]), strict=True)) for r in rows]


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()
