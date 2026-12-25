"""The web model builder: a small JSON API and the static page that uses it.

Administrators sign in with a password and can save and publish. In demo mode, visitors can
also try changes. Their changes stay in the browser and are limited to the published tables.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from importlib import resources
from math import isclose
from pathlib import Path

from anyio import CapacityLimiter, to_thread
from mcp.server import MCPServer
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import postgres
from .compiler import Query, TimeRange
from .engine import Engine
from .i18n import MetriglotError
from .model import FieldRef, Filter, Id, Model, from_data
from .store import Store

COOKIE = "metriglot_session"
SESSION_SECONDS = 12 * 3600
MAX_BODY = 512 * 1024
FILES = {"app.js": "text/javascript", "style.css": "text/css"}
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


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


class LoginBody(_Body):
    password: str = Field(max_length=500)


@dataclass
class Builder:
    engine: Engine
    store: Store | None = None
    password: str | None = None
    demo: bool = False
    checks: list[dict] = field(default_factory=list)
    compare_dsns: list[str] = field(default_factory=list)
    secure_cookie: bool = False

    def __post_init__(self) -> None:
        self._secret = secrets.token_bytes(32)
        self._failures: list[float] = []
        # Slow queries from visitors must not use up every worker thread.
        self._limiter = CapacityLimiter(4)
        if self.store:
            self.engine.model = from_data(self.store.get())

    # --- sessions --------------------------------------------------------------------------

    def _sign(self, expires: int) -> str:
        return hmac.new(self._secret, str(expires).encode(), hashlib.sha256).hexdigest()

    def is_admin(self, request: Request) -> bool:
        expires, _, signature = request.cookies.get(COOKIE, "").partition(".")
        if not (expires.isascii() and expires.isdigit() and signature.isascii()):
            return False
        valid = hmac.compare_digest(signature, self._sign(int(expires)))
        return valid and int(expires) > time.time()

    def login(self, body: LoginBody) -> Response:
        now = time.monotonic()
        self._failures = [t for t in self._failures if now - t < 60]
        if len(self._failures) >= 5:
            raise MetriglotError("TOO_MANY_ATTEMPTS")
        if not self.password or not hmac.compare_digest(
            body.password.encode(), self.password.encode()
        ):
            self._failures.append(now)
            raise MetriglotError("WRONG_PASSWORD")
        expires = int(time.time()) + SESSION_SECONDS
        response = JSONResponse({"ok": True})
        response.set_cookie(
            COOKIE,
            f"{expires}.{self._sign(expires)}",
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            secure=self.secure_cookie,
        )
        return response

    def logout(self, body: _Body) -> Response:
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=self.secure_cookie)
        return response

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
            "published": live.to_data(),
            "draft": document or {"model": live.to_data(), "checks": self.checks},
            "versions": self.store.versions() if self.store else [{"version": 1, "note": ""}],
            "catalog": postgres.catalog(
                self.engine.dsn,
                sorted({t.db_schema for t in live.tables}),
                self.engine.limits,
            ),
        }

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
        for dsn in dict.fromkeys([self.engine.dsn, *self.compare_dsns]):
            row = {"login": postgres.login_name(dsn, self.limits), "measure": measure}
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

    # --- routes --------------------------------------------------------------------------------

    def add_routes(self, server: MCPServer) -> None:
        def route(path: str, schema: type[_Body] | None, call: Callable, admin_only=False) -> None:
            method = "POST" if schema else "GET"

            @server.custom_route(f"/api/{path}", methods=[method])
            async def handler(request: Request) -> Response:
                locale = request_locale(request)
                try:
                    admin = self.is_admin(request)
                    public = path in ("login", "logout") or self.demo
                    if not admin and (admin_only or not public):
                        raise MetriglotError("SIGN_IN_REQUIRED")
                    args = [await _read(request, schema)] if schema else []
                    if not admin_only and path not in ("login", "logout"):
                        args.append(admin)
                    data = await to_thread.run_sync(lambda: call(*args), limiter=self._limiter)
                    if isinstance(data, Response):
                        return data
                    return _json(data, locale)
                except MetriglotError as e:
                    status = 401 if e.code in ("SIGN_IN_REQUIRED", "WRONG_PASSWORD") else 400
                    return _json({"error": e}, locale, status)

        route("login", LoginBody, self.login)
        route("logout", _Body, self.logout)
        route("state", None, self.state)
        route("validate", Document, lambda b, a: {"model": self.model(b.model, a).to_data()})
        route("preview", PreviewBody, self.preview)
        route("values", ValuesBody, self.values)
        route("relationships", Document, self.relationships)
        route("check", Document, self.check)
        route("diff", Document, self.diff)
        if self.store:
            route("draft", Document, self.save, admin_only=True)
            route("publish", PublishBody, self.publish, admin_only=True)
            route("rollback", RollbackBody, self.rollback, admin_only=True)

        web = resources.files("metriglot") / "web"
        messages = {
            f.name.removesuffix(".json"): json.loads(f.read_text(encoding="utf-8"))
            for f in (web / "i18n").iterdir()
        }

        def static(path: str, text: str, kind: str) -> None:
            @server.custom_route(path, methods=["GET"])
            async def serve(request: Request) -> Response:
                return Response(text, media_type=kind, headers=HEADERS)

        static("/", (web / "index.html").read_text(encoding="utf-8"), "text/html")
        static("/i18n.json", json.dumps(messages, ensure_ascii=False), "application/json")
        for name, kind in FILES.items():
            static(f"/{name}", (web / name).read_text(encoding="utf-8"), kind)


def request_locale(request: Request) -> str | None:
    return request.headers.get("accept-language", "").split(",")[0].split(";")[0].strip() or None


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


async def _read(request: Request, schema: type[_Body]) -> _Body:
    # A JSON content type cannot be sent by another site's form.
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise MetriglotError("REQUEST_INVALID", detail="expected application/json")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise MetriglotError("REQUEST_INVALID", detail="too large")
    try:
        return schema.model_validate_json(bytes(body))
    except ValidationError as e:
        where = ".".join(map(str, e.errors()[0]["loc"]))
        raise MetriglotError("REQUEST_INVALID", detail=where or "body") from e


def _json(data: dict, locale: str | None, status: int = 200) -> Response:
    def default(value: object) -> object:
        if isinstance(value, MetriglotError):
            return value.to_dict(locale)
        raise TypeError(type(value))

    text = json.dumps(data, ensure_ascii=False, default=default)
    return Response(text, status, media_type="application/json", headers=HEADERS)
