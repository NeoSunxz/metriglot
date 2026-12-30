"""Everything Metriglot keeps for itself, in a PostgreSQL schema apart from the business data."""

from __future__ import annotations

import hashlib
import secrets
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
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
CREATE TABLE IF NOT EXISTS metriglot.settings (
  key text PRIMARY KEY,
  value jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS metriglot.users (
  id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  username text NOT NULL UNIQUE,
  name text NOT NULL,
  role text NOT NULL CHECK (role IN ('admin', 'member')),
  login text NOT NULL,
  password text NOT NULL,
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  seen_at timestamptz
);
CREATE TABLE IF NOT EXISTS metriglot.conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  model_id text NOT NULL,
  owner text NOT NULL,
  title text NOT NULL,
  pinned boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE metriglot.conversations ADD COLUMN IF NOT EXISTS unread boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS conversations_owner
  ON metriglot.conversations (owner, model_id, updated_at DESC);
CREATE TABLE IF NOT EXISTS metriglot.messages (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conversation_id uuid NOT NULL REFERENCES metriglot.conversations ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('user', 'assistant')),
  content text NOT NULL,
  parts jsonb NOT NULL DEFAULT '[]',
  status text NOT NULL DEFAULT 'done',
  usage jsonb,
  ms int,
  rating smallint NOT NULL DEFAULT 0,
  comment text NOT NULL DEFAULT '',
  rated_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conversation ON metriglot.messages (conversation_id, id);
CREATE TABLE IF NOT EXISTS metriglot.usage (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_id text NOT NULL,
  at timestamptz NOT NULL DEFAULT now(),
  owner text NOT NULL,
  name text NOT NULL,
  ai_model text NOT NULL,
  input_tokens int NOT NULL,
  cached_tokens int NOT NULL,
  output_tokens int NOT NULL,
  status text NOT NULL,
  ms int NOT NULL
);
CREATE INDEX IF NOT EXISTS usage_at ON metriglot.usage (model_id, at);
-- Up to version 0.1 dashboards were called reports.
DO $$ BEGIN
  IF to_regclass('metriglot.dashboards') IS NULL THEN
    ALTER TABLE IF EXISTS metriglot.reports RENAME TO dashboards;
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS metriglot.dashboards (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  model_id text NOT NULL,
  owner text NOT NULL,
  author text NOT NULL,
  title text NOT NULL,
  shared boolean NOT NULL DEFAULT false,
  items jsonb NOT NULL,
  settings jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE metriglot.dashboards ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}';
CREATE TABLE IF NOT EXISTS metriglot.reports (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  model_id text NOT NULL,
  owner text NOT NULL,
  author text NOT NULL,
  title text NOT NULL,
  shared boolean NOT NULL DEFAULT false,
  content jsonb NOT NULL,
  results jsonb NOT NULL,
  question text,
  ai_model text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE metriglot.reports ADD COLUMN IF NOT EXISTS version int NOT NULL DEFAULT 1;
ALTER TABLE metriglot.reports ADD COLUMN IF NOT EXISTS previous jsonb;
CREATE TABLE IF NOT EXISTS metriglot.links (
  report_id uuid PRIMARY KEY REFERENCES metriglot.reports ON DELETE CASCADE,
  owner text NOT NULL,
  hash text NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  opened int NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS metriglot.attachments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  model_id text NOT NULL,
  owner text NOT NULL,
  conversation_id uuid REFERENCES metriglot.conversations ON DELETE CASCADE,
  name text NOT NULL,
  media text,
  data bytea,
  sheet jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS attachments_owner ON metriglot.attachments (owner, created_at);
CREATE INDEX IF NOT EXISTS attachments_conversation ON metriglot.attachments (conversation_id);
CREATE TABLE IF NOT EXISTS metriglot.favorites (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_id text NOT NULL,
  owner text NOT NULL,
  text text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner, model_id, text)
);
"""


class Store:
    def __init__(self, dsn: str, model_id: str, initial: dict) -> None:
        """`initial` is the model of the file. It counts until somebody publishes another one."""
        self.dsn, self.model_id = dsn, model_id
        with self._connect() as conn:
            conn.execute(SETUP)
            conn.execute(
                "INSERT INTO metriglot.versions (model_id, version, model, note)"
                " VALUES (%s, 1, %s, '') ON CONFLICT (model_id, version) DO UPDATE"
                " SET model = excluded.model WHERE NOT EXISTS"
                " (SELECT FROM metriglot.versions v WHERE v.model_id = %s AND v.version > 1)",
                [model_id, Jsonb(initial), model_id],
            )

    @contextmanager
    def _connect(self):
        try:
            with psycopg.connect(self.dsn, connect_timeout=10) as conn:
                yield conn
        except psycopg.Error as e:
            raise MetriglotError("DATABASE_ERROR", sqlstate=e.sqlstate or "connection") from e

    def rows(self, sql: str, parameters: list | None = None) -> list[dict]:
        with self._connect() as conn:
            return conn.cursor(row_factory=dict_row).execute(sql, parameters).fetchall()

    def run(self, sql: str, parameters: list | None = None) -> int:
        """Change something. Returns how many rows were changed."""
        with self._connect() as conn:
            return conn.execute(sql, parameters).rowcount

    def setting(self, key: str, initial: object = None) -> object:
        """A stored setting. With `initial`, that value is stored first if there is none."""
        if initial is not None:
            self.run(
                "INSERT INTO metriglot.settings VALUES (%s, %s) ON CONFLICT DO NOTHING",
                [key, Jsonb(initial)],
            )
        rows = self.rows("SELECT value FROM metriglot.settings WHERE key = %s", [key])
        return rows[0]["value"] if rows else None

    def set_setting(self, key: str, value: object) -> None:
        self.run(
            "INSERT INTO metriglot.settings VALUES (%s, %s)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            [key, Jsonb(value)],
        )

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
