"""Ties model, compiler, database and audit log together."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from . import postgres
from .compiler import Query, compile_query
from .i18n import MetriglotError
from .model import Model


class Engine:
    def __init__(
        self,
        model: Model,
        dsn: str,
        limits: postgres.Limits | None = None,
        audit_path: Path | None = None,
        on_query: Callable[[dict], None] | None = None,
    ) -> None:
        self.model, self.dsn, self.audit_path = model, dsn, audit_path
        self.on_query = on_query
        self.limits = limits or postgres.Limits()

    def query(self, query: Query, locale: str | None = None) -> dict:
        started = time.monotonic()
        entry: dict = {"at": datetime.now(UTC).isoformat(), "model": self.model.id}
        entry["request"] = query.model_dump(mode="json", exclude_defaults=True)
        try:
            compiled = compile_query(self.model, query, locale)
            entry["sql"] = compiled.sql
            rows, truncated = postgres.execute(self.dsn, compiled, self.model, self.limits)
            entry |= {"status": "ok", "rows": len(rows), "truncated": truncated}
        except MetriglotError as e:
            entry |= {"status": "error", "error": e.code}
            raise
        finally:
            entry["ms"] = round((time.monotonic() - started) * 1000)
            self._audit(entry)
        return {
            "columns": compiled.columns,
            "rows": rows,
            "truncated": truncated,
            "timezone": self.model.timezone,
        }

    def _audit(self, entry: dict) -> None:
        if self.audit_path:
            with self.audit_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        if self.on_query:
            self.on_query(entry)
