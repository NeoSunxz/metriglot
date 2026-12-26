"""Reports: documents with text and figures whose numbers stay as they were when it was written.

The text may come from the AI or from people. The numbers never do: a figure names a result that
the server queried and stored, so neither an AI nor a browser can put other numbers into it.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .accounts import User
from .compiler import Query
from .engine import Engine
from .i18n import MetriglotError
from .results import Compare, run, shown
from .store import Store

RESULTS = 60  # in one report
KEEP = (
    "version = version + 1, previous = jsonb_build_object("
    "'title', title, 'content', content, 'results', results),"
)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Figure(_Body):
    result: str = Field(pattern=r"^r\d{1,4}$", description="Id of a query result, such as r3")
    title: str = Field(min_length=1, max_length=200)
    view: Literal["number", "table", "pivot", "bar", "line", "area", "pie"] | None = Field(
        default=None, description="number shows the values of a single row side by side"
    )
    note: str = Field(default="", max_length=1000, description="What to see in it, if not obvious")
    wide: bool = Field(default=True, description="false puts two figures next to each other")


class Section(_Body):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(default="", max_length=8000, description="Markdown without headings")
    figures: list[Figure] = Field(default=[], max_length=12)


class Content(_Body):
    title: str = Field(min_length=1, max_length=200)
    start: date | None = Field(default=None, description="First day the report is about")
    end: date | None = Field(default=None, description="Last day the report is about")
    summary: str = Field(default="", max_length=4000, description="Markdown without headings")
    sections: list[Section] = Field(default=[], max_length=30)

    def results(self) -> set[str]:
        return {f.result for s in self.sections for f in s.figures}


class ReportBody(Content):
    id: UUID | None = None


class FigureBody(_Body):
    id: UUID
    request: Query
    compare: Compare = "none"


class ShareBody(_Body):
    id: UUID
    shared: bool


class LinkBody(_Body):
    id: UUID
    days: Literal[0, 7, 30, 90]  # 0 ends the link


class OpenBody(_Body):
    token: str = Field(max_length=100)


def result(engine: Engine, request: Query, compare: Compare, locale: str | None) -> dict:
    """What a figure keeps of a query."""
    output = run(engine, request, compare, locale)
    at = datetime.now(UTC).isoformat(timespec="seconds")
    return shown(engine, request, output, locale) | {"at": at}


class Reports:
    def __init__(self, store: Store, model_id: str, engine: Callable[[User], Engine]) -> None:
        self.store, self.model_id, self.engine = store, model_id, engine

    def list(self, user: User) -> dict:
        rows = self.store.rows(
            "SELECT id, title, author, shared, owner = %s AS mine, created_at, updated_at,"
            " content ->> 'start' AS start, content ->> 'end' AS end,"
            " left(content ->> 'summary', 400) AS summary"
            " FROM metriglot.reports WHERE model_id = %s AND (owner = %s OR shared)"
            " ORDER BY created_at DESC, id LIMIT 200",
            [user.owner, self.model_id, user.owner],
        )
        return {"reports": rows}

    def get(self, user: User, report: UUID) -> dict:
        rows = self.store.rows(
            "SELECT id, title, author, shared, owner = %s AS mine, created_at, updated_at,"
            " version, previous IS NOT NULL AS can_undo, content, results, question, ai_model"
            " FROM metriglot.reports"
            " WHERE id = %s AND model_id = %s AND (owner = %s OR shared)",
            [user.owner, report, self.model_id, user.owner],
        )
        if not rows:
            raise MetriglotError("NOT_FOUND")
        found = rows[0] | rows[0].pop("content")
        if found["mine"] or user.is_admin:
            links = self.store.rows(
                "SELECT expires_at, opened FROM metriglot.links"
                " WHERE report_id = %s AND expires_at > now()",
                [report],
            )
            found["link"] = links[0] if links else None
        return found

    def own(self, user: User, report: UUID) -> dict | None:
        """A report this user may change. None if there is none any more."""
        try:
            return self._own(user, report)
        except MetriglotError:
            return None

    def _own(self, user: User, report: UUID) -> dict:
        """Only authors edit: figures added by someone else could show rows of another login."""
        found = self.get(user, report)
        if not found["mine"]:
            raise MetriglotError("FORBIDDEN")
        return found

    def add(
        self, user: User, content: Content, results: dict, question: str = "", ai_model: str = ""
    ) -> dict:
        kept = _kept(content, results)
        return self.store.rows(
            "INSERT INTO metriglot.reports"
            " (model_id, owner, author, title, content, results, question, ai_model)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, title",
            [self.model_id, user.owner, user.name or user.username or "", content.title]
            + [_stored(content), Jsonb(kept), question or None, ai_model or None],
        )[0]

    def save(
        self, user: User, body: ReportBody, results: dict | None = None, keep: bool = True
    ) -> dict:
        """`results` replaces the numbers the report has. The browser cannot send any.
        `keep` makes it possible to go back to the version before."""
        if body.id is None:
            return self.add(user, body, {})
        kept = _kept(body, results or self._own(user, body.id)["results"])
        self.store.run(
            f"UPDATE metriglot.reports SET {KEEP if keep else ''} title = %s, content = %s,"
            " results = %s, updated_at = now() WHERE id = %s",
            [body.title, _stored(body), Jsonb(kept), body.id],
        )
        return {"id": body.id, "title": body.title}

    def undo(self, user: User, report: UUID) -> dict:
        """Swap with the version before, so that doing it twice changes nothing."""
        self._own(user, report)
        self.store.run(
            f"UPDATE metriglot.reports SET {KEEP} title = previous ->> 'title',"
            " content = previous -> 'content', results = previous -> 'results',"
            " updated_at = now() WHERE id = %s AND previous IS NOT NULL",
            [report],
        )
        return {"ok": True}

    def figure(self, user: User, body: FigureBody, locale: str | None) -> dict:
        """Query now, with the author's login, and keep the numbers for a figure."""
        results = self._own(user, body.id)["results"]
        if len(results) >= RESULTS:
            detail = f"a report keeps at most {RESULTS} results"
            raise MetriglotError("REQUEST_INVALID", detail=detail)
        found = result(self.engine(user), body.request, body.compare, locale)
        name = f"r{max((int(r[1:]) for r in results), default=0) + 1}"
        self.store.run(
            "UPDATE metriglot.reports SET results = results || %s WHERE id = %s",
            [Jsonb({name: found}), body.id],
        )
        return {"name": name, "result": found}

    def share(self, user: User, body: ShareBody) -> dict:
        """Everyone then sees the numbers that the author was allowed to see."""
        found = self.get(user, body.id)
        if user.role == "guest" or not (found["mine"] or (user.is_admin and not body.shared)):
            raise MetriglotError("FORBIDDEN")
        self.store.run(
            "UPDATE metriglot.reports SET shared = %s WHERE id = %s", [body.shared, body.id]
        )
        return {"ok": True}

    def link(self, user: User, body: LinkBody, allowed: bool) -> dict:
        """Make a new link that works without an account, or end the one there is. The token is
        returned once, and only its hash is stored."""
        found = self.get(user, body.id)
        if not body.days:
            if not (found["mine"] or user.is_admin):
                raise MetriglotError("FORBIDDEN")
            self.store.run("DELETE FROM metriglot.links WHERE report_id = %s", [body.id])
            return {"link": None}
        if not found["mine"] or not allowed:
            raise MetriglotError("LINKS_NOT_ALLOWED")
        token = secrets.token_urlsafe(32)
        link = self.store.rows(
            "INSERT INTO metriglot.links (report_id, owner, hash, expires_at)"
            " VALUES (%s, %s, %s, now() + %s * interval '1 day')"
            " ON CONFLICT (report_id) DO UPDATE SET owner = excluded.owner,"
            " hash = excluded.hash, expires_at = excluded.expires_at, opened = 0,"
            " created_at = now() RETURNING expires_at, opened",
            [body.id, user.owner, _hash(token), body.days],
        )[0]
        return {"token": token, "link": link}

    def open(self, token: str, members_may: bool) -> dict:
        """A report for people without an account. They see text and numbers, but nothing about
        the database, the question or other people. Links end with the rights of who made them."""
        rows = self.store.rows(
            "UPDATE metriglot.links l SET opened = opened + 1 FROM metriglot.reports r"
            " WHERE l.hash = %s AND l.expires_at > now() AND r.id = l.report_id"
            " AND r.model_id = %s AND (l.owner = 'admin' OR EXISTS (SELECT FROM metriglot.users u"
            " WHERE l.owner = 'user:' || u.id AND u.active AND (u.role = 'admin' OR %s)))"
            " RETURNING r.title, r.author, r.created_at, r.version, r.content, r.results,"
            " r.ai_model, l.expires_at",
            [_hash(token), self.model_id, members_may],
        )
        if not rows:
            raise MetriglotError("LINK_ENDED")
        found = rows[0] | rows[0].pop("content")
        shown = ("columns", "rows", "truncated", "compare", "before", "at")
        found["results"] = {
            name: {k: r[k] for k in shown if k in r} | {"request": {"measures": []}, "sql": ""}
            for name, r in found["results"].items()
        }
        return found

    def copy(self, user: User, report: UUID, title: str) -> dict:
        self.get(user, report)
        return self.store.rows(
            "INSERT INTO metriglot.reports"
            " (model_id, owner, author, title, content, results, question, ai_model)"
            " SELECT model_id, %s, %s, %s, content, results, question, ai_model"
            " FROM metriglot.reports WHERE id = %s RETURNING id",
            [user.owner, user.name or user.username or "", title, report],
        )[0]

    def delete(self, user: User, report: UUID) -> dict:
        if not (self.get(user, report)["mine"] or user.is_admin):
            raise MetriglotError("FORBIDDEN")
        self.store.run("DELETE FROM metriglot.reports WHERE id = %s", [report])
        return {"ok": True}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _stored(content: Content) -> Jsonb:
    return Jsonb(content.model_dump(mode="json", exclude={"id", "title"}))


def _kept(content: Content, results: dict) -> dict:
    """The results that figures use. Others would only take up space."""
    wanted = content.results()
    if unknown := sorted(wanted - results.keys()):
        known = ", ".join(results) or "none"
        detail = f"unknown results: {', '.join(unknown)}. Known results: {known}"
        raise MetriglotError("REQUEST_INVALID", detail=detail)
    return {name: r for name, r in results.items() if name in wanted}
