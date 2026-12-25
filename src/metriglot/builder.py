"""What the web app does, independent of HTTP: model, check, publish, ask, manage access.

`routes.py` serves it over HTTP and handles sign-in.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from math import isclose
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import postgres
from .assistant import Assistant
from .compiler import Query, TimeRange
from .engine import Engine
from .i18n import MetriglotError
from .model import FieldRef, Filter, Id, Model, from_data
from .store import Store


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Check(_Body):
    """A number someone already knows to be right."""

    measure: Id
    start: date | None = None
    end: date | None = None
    currency: str | None = None
    expected: float | None = None


class Document(_Body):
    model: dict
    checks: list[Check] = Field(default=[], max_length=50)


class PreviewBody(_Body):
    model: dict
    measure: Id
    by: FieldRef | None = None
    grain: str | None = Field(default=None, pattern="^(day|week|month|quarter|year)$")


class ValuesBody(_Body):
    model: dict
    field: FieldRef


class PublishBody(Document):
    note: str = Field(default="", max_length=200)


class RollbackBody(_Body):
    version: int


class KeyBody(_Body):
    name: str = Field(min_length=1, max_length=60)
    login: str


class DeleteKeyBody(_Body):
    id: int


class Turn(_Body):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class AskBody(_Body):
    messages: list[Turn] = Field(min_length=1, max_length=21)
    login: str | None = None


@dataclass
class Builder:
    engine: Engine
    store: Store | None = None
    password: str | None = None
    demo: bool = False
    checks: list[dict] = field(default_factory=list)
    compare_dsns: list[str] = field(default_factory=list)
    secure_cookie: bool = False
    assistant: Assistant | None = None
    daily_questions: int = 100  # visitors of a demo share this many

    def __post_init__(self) -> None:
        self._logins: dict[str, str] = {}
        self._asked: list[float] = []
        if self.store:
            self.engine.model = from_data(self.store.get())

    # --- who is asking -------------------------------------------------------------------------

    @property
    def logins(self) -> dict[str, str]:
        """Database login -> connection string. The first one is the default."""
        if not self._logins:
            for dsn in [self.engine.dsn, *self.compare_dsns]:
                self._logins.setdefault(postgres.login_name(dsn, self.limits), dsn)
        return self._logins

    def engine_for(
        self, source: str, who: str | None = None, login: str | None = None, question: str = ""
    ) -> Engine:
        """The published model, run as a login, with every query written to the log."""
        login = login or next(iter(self.logins))
        if login not in self.logins:
            raise MetriglotError("UNKNOWN_LOGIN", login=login)
        about = {"source": source, "who": who, "login": login, "question": question or None}

        def on_query(entry: dict) -> None:
            self.store.log(entry | about)

        e = self.engine
        log = on_query if self.store else None
        return Engine(e.model, self.logins[login], e.limits, e.audit_path, log)

    def agent_engine(self, key: str | None) -> Engine:
        """For an AI agent. Without a key, only a demo or a server without accounts answers."""
        if key:
            found = self.store.find_key(key) if self.store else None
            if not found:
                raise MetriglotError("KEY_INVALID")
            return self.engine_for("agent", *found)
        if not self.open_to_agents:
            raise MetriglotError("KEY_REQUIRED")
        return self.engine_for("agent")

    @property
    def open_to_agents(self) -> bool:
        return self.demo or not self.password

    def ask(self, body: AskBody, admin: bool, locale: str | None) -> Iterator[dict]:
        if not admin and not self.demo:
            raise MetriglotError("SIGN_IN_REQUIRED")
        if not self.assistant:
            raise MetriglotError("AI_NOT_SET_UP")
        if body.messages[0].role != "user" or body.messages[-1].role != "user":
            raise MetriglotError("REQUEST_INVALID", detail="messages")
        if not admin:
            now = time.time()
            self._asked = [t for t in self._asked if now - t < 86400]
            if len(self._asked) >= self.daily_questions:
                raise MetriglotError("AI_LIMIT_REACHED", limit=self.daily_questions)
            self._asked.append(now)
        question = body.messages[-1].content
        engine = self.engine_for("page", "admin" if admin else None, body.login, question)
        return self._answer(engine, body, locale)

    def _answer(self, engine: Engine, body: AskBody, locale: str | None) -> Iterator[dict]:
        queried = False
        for event in self.assistant.answer(engine, [m.model_dump() for m in body.messages], locale):
            queried = queried or event["type"] == "query"
            if event["type"] in ("done", "error") and not queried and engine.on_query:
                # Also log questions that led to no query, for example about undefined measures.
                engine.on_query({"error": event["error"].code if "error" in event else None})
            yield event

    # --- models ------------------------------------------------------------------------------

    def model(self, data: dict, admin: bool) -> Model:
        """Validate a model sent by the browser."""
        if not admin:
            # Bounded before validation, whose cost grows with the number of join paths.
            sizes = {"tables": 20, "relationships": 20, "measures": 60}
            if any(len(data.get(key) or []) > n for key, n in sizes.items()):
                raise MetriglotError("NOT_ALLOWED_IN_DEMO")
        model = from_data(data)
        live = self.engine.model
        if model.id != live.id:
            raise MetriglotError("MODEL_INVALID", detail="the model id cannot be changed")
        if not admin:
            schemas = {t.db_schema for t in live.tables}
            allowed = model.row_security == live.row_security
            if not allowed or any(t.db_schema not in schemas for t in model.tables):
                raise MetriglotError("NOT_ALLOWED_IN_DEMO")
        return model

    def run(self, model: Model, query: Query, dsn: str | None = None) -> dict:
        e = self.engine
        return Engine(model, dsn or e.dsn, e.limits, e.audit_path).query(query)

    # --- endpoints -----------------------------------------------------------------------------

    def state(self, admin: bool) -> dict:
        live = self.engine.model
        document = self.store.draft() if self.store and admin else None
        return {
            "admin": admin,
            "can_sign_in": bool(self.password),
            "can_store": self.store is not None,
            "ai_model": self.assistant.model if self.assistant else None,
            "open_to_agents": self.open_to_agents,
            "logins": list(self.logins),
            "published": live.to_data(),
            "draft": document or {"model": live.to_data(), "checks": self.checks},
            "versions": self.store.versions() if self.store else [{"version": 1, "note": ""}],
            "catalog": postgres.catalog(
                self.engine.dsn,
                sorted({t.db_schema for t in live.tables}),
                self.engine.limits,
            ),
        }

    def validate(self, body: Document, admin: bool) -> dict:
        return {"model": self.model(body.model, admin).to_data()}

    def preview(self, body: PreviewBody, admin: bool) -> dict:
        model = self.model(body.model, admin)
        return self.headline(model, body.measure, body.by, body.grain)

    def headline(
        self, model: Model, measure: str, by: str | None = None, grain: str | None = None
    ) -> dict:
        """A measure's value, split by currency when it has several."""
        dimensions = [d for d in [by, *_currency_fields(model, measure)] if d]
        query = Query(
            measures=[measure],
            dimensions=dimensions,
            time=TimeRange(grain=grain) if grain else None,
            limit=50,
        )
        return self.run(model, query)

    def values(self, body: ValuesBody, admin: bool) -> dict:
        model = self.model(body.model, admin)
        return {"values": postgres.field_values(self.engine.dsn, model, body.field, self.limits)}

    @property
    def limits(self) -> postgres.Limits:
        return self.engine.limits

    def relationships(self, body: Document, admin: bool) -> dict:
        model = self.model(body.model, admin)
        return {"results": postgres.check_relationships(self.engine.dsn, model, self.limits)}

    def check(self, body: Document, admin: bool) -> dict:
        model = self.model(body.model, admin)
        out = []
        for c in body.checks:
            try:
                out.append(self._check(model, c))
            except MetriglotError as e:
                out.append({"error": e})
        return {"results": out, "access": self._access(model, body.checks)}

    def _check(self, model: Model, c: Check) -> dict:
        actual = self._actual(model, c)
        if c.expected is None:
            return {"actual": actual, "status": "empty"}
        if _same(actual, c.expected):
            return {"actual": actual, "status": "match"}
        out = {"actual": actual, "status": "differs", "hints": []}
        out["difference"] = c.expected - (actual or 0)
        # Try the usual causes and report only those that explain the number exactly.
        if model.timezone != "UTC" and (c.start or c.end):
            other = model.model_copy(update={"timezone": "UTC"})
            if _same(self._actual(other, c), c.expected):
                out["hints"].append({"cause": "timezone", "timezone": model.timezone})
        for base in model.base_measures(c.measure):
            if base.where:
                changed = [
                    m.model_copy(update={"where": []}) if m.id == base.id else m
                    for m in model.measures
                ]
                other = model.model_copy(update={"measures": changed})
                if _same(self._actual(other, c), c.expected):
                    out["hints"].append({"cause": "condition", "measure": base.id})
        return out

    def _actual(self, model: Model, c: Check) -> float | None:
        fields = _currency_fields(model, c.measure) if c.currency else []
        query = Query(
            measures=[c.measure],
            filters=[Filter(field=f, values=[c.currency]) for f in fields],
            time=TimeRange(start=c.start, end=c.end) if c.start or c.end else None,
        )
        return self.run(model, query)["rows"][0][c.measure]

    def _access(self, model: Model, checks: list[Check]) -> list[dict]:
        """The same measure as seen by each database login."""
        measure = next(
            (c.measure for c in checks if not _currency_fields(model, c.measure)),
            next((m.id for m in model.measures if not _currency_fields(model, m.id)), None),
        )
        if measure is None:
            return []
        out = []
        for login, dsn in self.logins.items():
            row = {"login": login, "measure": measure}
            try:
                rows = self.run(model, Query(measures=[measure]), dsn)["rows"]
                out.append(row | {"value": rows[0][measure]})
            except MetriglotError as e:
                out.append(row | {"error": e})
        return out

    def diff(self, body: Document, admin: bool) -> dict:
        """What changes for people who already use the published measures."""
        model, live = self.model(body.model, admin), self.engine.model
        new, old = ({m.id: m for m in x.measures} for x in (model, live))
        out = []
        for mid in dict.fromkeys([*old, *new]):
            change = "added" if mid not in old else "removed" if mid not in new else None
            sides: dict[str, object] = {}
            for name, source in (("before", live), ("after", model)):
                if mid in (old if name == "before" else new):
                    try:
                        sides[name] = self.headline(source, mid)["rows"]
                    except MetriglotError as e:
                        sides[name] = {"error": e}
            if change is None:
                if new[mid] == old[mid] and sides["before"] == sides["after"]:
                    continue
                change = "changed" if new[mid] != old[mid] else "affected"
            out.append({"measure": mid, "change": change} | sides)
        return {"changes": out, "same": model == live}

    def save(self, body: Document) -> dict:
        self.model(body.model, admin=True)
        self.store.save_draft(body.model_dump(mode="json"))
        return {"ok": True}

    def publish(self, body: PublishBody) -> dict:
        model = self.model(body.model, admin=True)
        postgres.check_live(self.engine.dsn, model, self.limits)
        self.store.save_draft(
            {"model": body.model, "checks": body.model_dump(mode="json")["checks"]}
        )
        self.store.publish(model.to_data(), body.note)
        self.engine.model = model
        return {"versions": self.store.versions(), "published": model.to_data()}

    def rollback(self, body: RollbackBody) -> dict:
        """Publish an old version again, so the history stays complete."""
        model = self.model(self.store.get(body.version), admin=True)
        postgres.check_live(self.engine.dsn, model, self.limits)
        self.store.publish(model.to_data(), f"= {body.version}")
        self.engine.model = model
        return {"versions": self.store.versions(), "published": model.to_data()}

    # --- access for AI agents ------------------------------------------------------------------

    def list_keys(self) -> dict:
        return {"keys": self.store.keys()}

    def create_key(self, body: KeyBody) -> dict:
        if body.login not in self.logins:
            raise MetriglotError("UNKNOWN_LOGIN", login=body.login)
        return {"key": self.store.create_key(body.name, body.login)} | self.list_keys()

    def delete_key(self, body: DeleteKeyBody) -> dict:
        self.store.delete_key(body.id)
        return self.list_keys()

    def log(self) -> dict:
        return {"queries": self.store.logged()}

    # --- one entry point for every caller --------------------------------------------------------

    def endpoints(self) -> dict[str, tuple[type[_Body] | None, Callable, bool]]:
        """Path -> request schema, function, and whether only an administrator may call it."""
        out: dict[str, tuple[type[_Body] | None, Callable, bool]] = {
            "state": (None, self.state, False),
            "validate": (Document, self.validate, False),
            "preview": (PreviewBody, self.preview, False),
            "values": (ValuesBody, self.values, False),
            "relationships": (Document, self.relationships, False),
            "check": (Document, self.check, False),
            "diff": (Document, self.diff, False),
        }
        if self.store:
            out["draft"] = (Document, self.save, True)
            out["publish"] = (PublishBody, self.publish, True)
            out["rollback"] = (RollbackBody, self.rollback, True)
            out["keys"] = (None, self.list_keys, True)
            out["key/create"] = (KeyBody, self.create_key, True)
            out["key/delete"] = (DeleteKeyBody, self.delete_key, True)
            out["log"] = (None, self.log, True)
        return out

    def call(self, path: str, body: bytes | str, admin: bool) -> dict:
        schema, function, admin_only = self.endpoints()[path]
        if not admin and (admin_only or not self.demo):
            raise MetriglotError("SIGN_IN_REQUIRED")
        args = [parse_body(schema, body)] if schema else []
        return function(*args) if admin_only else function(*args, admin)


def parse_body(schema: type[_Body], body: bytes | str) -> _Body:
    try:
        return schema.model_validate_json(body)
    except ValidationError as e:
        where = ".".join(map(str, e.errors()[0]["loc"]))
        raise MetriglotError("REQUEST_INVALID", detail=where or "body") from e


def dumps(data: dict, locale: str | None) -> str:
    """JSON with errors translated for the reader."""

    def default(value: object) -> object:
        if isinstance(value, MetriglotError):
            return value.to_dict(locale)
        raise TypeError(type(value))

    return json.dumps(data, ensure_ascii=False, default=default)


def load_checks(model_path: Path) -> list[dict]:
    """Known numbers may sit next to the model file as checks.yaml."""
    import yaml

    path = model_path.with_name("checks.yaml")
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [Check.model_validate(c).model_dump(mode="json") for c in data]


def _currency_fields(model: Model, measure: str) -> list[str]:
    fields = [b.currency_field for b in model.base_measures(measure) if b.currency_field]
    return list(dict.fromkeys(fields))


def _same(actual: float | None, expected: float) -> bool:
    return actual is not None and isclose(actual, expected, rel_tol=1e-9, abs_tol=0.00501)
