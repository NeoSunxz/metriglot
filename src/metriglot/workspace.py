"""What people do in the web app: conversations, reports, feedback, and its administration.

`builder.py` holds the modelling part. `routes.py` serves both over HTTP.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from datetime import date
from typing import Literal
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import Field

from .accounts import Accounts, User
from .assistant import shown
from .builder import Builder, _Body
from .compiler import Query, TimeRange
from .engine import Engine
from .i18n import MetriglotError, pick

TURNS = 10  # earlier questions the AI remembers
GUEST_DAYS = 7
GUEST_REPORTS = 500  # of all visitors together
LEVELS = {"guest": 0, "member": 1, "admin": 2}


class ChatBody(_Body):
    text: str = Field(min_length=1, max_length=4000)
    conversation: UUID | None = None
    replace: int | None = None  # ask again from this message on
    login: str | None = None
    model: str | None = None


class IdBody(_Body):
    id: UUID


class ConversationBody(_Body):
    id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=200)
    pinned: bool | None = None


class FeedbackBody(_Body):
    message: int
    rating: Literal[-1, 0, 1]
    comment: str = Field(default="", max_length=1000)


class ReportItem(_Body):
    title: str = Field(min_length=1, max_length=200)
    request: Query
    view: Literal["table", "bar", "line", "area", "pie"] | None = None


class ReportBody(_Body):
    id: UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    shared: bool = False
    items: list[ReportItem] = Field(max_length=20)


class ReportRunBody(_Body):
    id: UUID
    start: date | None = None
    end: date | None = None


class UserBody(_Body):
    id: int | None = None
    username: str = Field(pattern=r"^[A-Za-z0-9._@+-]{2,80}$")
    name: str = Field(min_length=1, max_length=80)
    role: Literal["admin", "member"]
    login: str
    active: bool = True
    password: str | None = Field(default=None, min_length=8, max_length=200)


class PasswordBody(_Body):
    current: str = Field(max_length=200)
    new: str = Field(min_length=8, max_length=200)


class SettingsBody(_Body):
    model: str | None = None
    daily_questions: int = Field(default=200, ge=1, le=100_000)
    notes: str = Field(default="", max_length=8000)
    starters: list[str] = Field(default=[], max_length=8)


class ModelBody(_Body):
    model: str


class Workspace:
    def __init__(self, builder: Builder) -> None:
        self.builder, self.store = builder, builder.store
        self.accounts = Accounts(builder.store, builder.password, builder.demo)

    @property
    def model_id(self) -> str:
        return self.builder.engine.model.id

    def settings(self) -> SettingsBody:
        return SettingsBody.model_validate(self.store.setting("workspace") or {})

    def me(self, user: User | None, locale: str | None) -> dict:
        """What the page needs first. Without a user it shows the sign-in form."""
        demo = self.builder.demo
        out = {"user": None, "demo": demo, "can_sign_in": bool(self.builder.password)}
        if user is None:
            return out
        assistant, settings = self.builder.assistant, self.settings()
        model = self.builder.engine.model
        ai = None
        if assistant:
            default = self._ai_model(settings, None)
            choices = assistant.models if user.role != "guest" else [default]
            ai = {"model": default, "models": choices}
        return out | {
            "user": {"role": user.role, "name": user.name, "username": user.username},
            "own_password": user.owner.startswith("user:"),
            "ai": ai,
            "logins": list(self.builder.logins) if user.may_choose_login else [],
            "open_to_agents": self.builder.open_to_agents,
            "starters": settings.starters
            or [text for q in model.questions if (text := pick(q, locale, model.default_locale))],
            "model": model.describe(locale)
            | {"lookups": sorted({r.to for r in model.relationships})},
            "label": pick(model.label, locale, model.default_locale) or model.id,
        }

    def _ai_model(self, settings: SettingsBody, wanted: str | None) -> str:
        models = self.builder.assistant.models
        return next((m for m in (wanted, settings.model) if m in models), models[0])

    def _engine(self, user: User, source: str, login: str | None, question: str = "") -> Engine:
        if not user.may_choose_login:
            login = user.login
        return self.builder.engine_for(source, user.username, login or user.login, question)

    # --- conversations -------------------------------------------------------------------------

    def conversations(self, user: User, _body: None, _locale: str | None) -> dict:
        rows = self.store.rows(
            "SELECT id, title, pinned, updated_at FROM metriglot.conversations"
            " WHERE owner = %s AND model_id = %s ORDER BY pinned DESC, updated_at DESC LIMIT 200",
            [user.owner, self.model_id],
        )
        return {"conversations": rows}

    def _conversation(self, user: User, conversation: UUID) -> dict:
        rows = self.store.rows(
            "SELECT id, title FROM metriglot.conversations WHERE id = %s AND owner = %s",
            [conversation, user.owner],
        )
        if not rows:
            raise MetriglotError("NOT_FOUND")
        return rows[0]

    def messages(self, user: User, body: IdBody, _locale: str | None) -> dict:
        found = self._conversation(user, body.id)
        rows = self.store.rows(
            "SELECT id, role, content, parts, status, usage, ms, rating, comment, created_at"
            " FROM metriglot.messages WHERE conversation_id = %s ORDER BY id",
            [body.id],
        )
        return {"conversation": found, "messages": rows}

    def change_conversation(self, user: User, body: ConversationBody, _locale: str | None) -> dict:
        self._conversation(user, body.id)
        self.store.run(
            "UPDATE metriglot.conversations SET title = coalesce(%s, title),"
            " pinned = coalesce(%s, pinned) WHERE id = %s",
            [body.title, body.pinned, body.id],
        )
        return {"ok": True}

    def delete_conversation(self, user: User, body: IdBody, _locale: str | None) -> dict:
        self._conversation(user, body.id)
        self.store.run("DELETE FROM metriglot.conversations WHERE id = %s", [body.id])
        return {"ok": True}

    def chat(self, user: User, body: ChatBody, locale: str | None) -> Iterator[dict]:
        """Check the request now. The answer is written while the returned events are read."""
        if not self.builder.assistant:
            raise MetriglotError("AI_NOT_SET_UP")
        if body.conversation:
            self._conversation(user, body.conversation)
        settings = self.settings()
        self._check_limit(user, settings)
        engine = self._engine(user, "page", body.login, body.text)
        ai_model = self._ai_model(settings, body.model if user.role != "guest" else None)
        return self._answer(user, body, engine, ai_model, settings.notes, locale)

    def _check_limit(self, user: User, settings: SettingsBody) -> None:
        if user.is_admin:
            return
        guest = user.role == "guest"
        # All visitors of a demo share one limit. Members have one each.
        who = "left(owner, 6) = %s" if guest else "owner = %s"
        limit = self.builder.daily_questions if guest else settings.daily_questions
        asked = self.store.rows(
            "SELECT count(*) AS n FROM metriglot.usage"
            f" WHERE at > now() - interval '1 day' AND {who}",
            ["guest:" if guest else user.owner],
        )
        if asked[0]["n"] >= limit:
            raise MetriglotError("AI_LIMIT_REACHED", limit=limit)

    def _start(self, user: User, body: ChatBody) -> tuple[dict, int]:
        """Store the question. Returns its conversation and message id."""
        if user.role == "guest" and not body.conversation:
            self._forget_guests()
        title = " ".join(body.text.split())[:80]
        if body.conversation:
            if body.replace:
                self.store.run(
                    "DELETE FROM metriglot.messages WHERE conversation_id = %s AND id >= %s",
                    [body.conversation, body.replace],
                )
            found = self.store.rows(
                "UPDATE metriglot.conversations SET updated_at = now() WHERE id = %s"
                " RETURNING id, title",
                [body.conversation],
            )
        else:
            found = self.store.rows(
                "INSERT INTO metriglot.conversations (model_id, owner, title)"
                " VALUES (%s, %s, %s) RETURNING id, title",
                [self.model_id, user.owner, title],
            )
        question = self.store.rows(
            "INSERT INTO metriglot.messages (conversation_id, role, content)"
            " VALUES (%s, 'user', %s) RETURNING id",
            [found[0]["id"], body.text],
        )
        return found[0], question[0]["id"]

    def _forget_guests(self) -> None:
        """Nothing limits how many visitors come, so what they leave behind must not pile up."""
        for table in ("conversations", "reports"):
            self.store.run(
                f"DELETE FROM metriglot.{table} WHERE left(owner, 6) = 'guest:'"
                " AND updated_at < now() - %s * interval '1 day'",
                [GUEST_DAYS],
            )
        self.store.run(
            "DELETE FROM metriglot.reports WHERE id IN (SELECT id FROM metriglot.reports"
            " WHERE left(owner, 6) = 'guest:' ORDER BY updated_at DESC OFFSET %s)",
            [GUEST_REPORTS],
        )

    def _history(self, conversation: UUID, question: str) -> list[dict]:
        """Earlier turns that got an answer, and what they queried, so follow-ups make sense."""
        rows = self.store.rows(
            "SELECT role, content, parts FROM metriglot.messages WHERE conversation_id = %s"
            " ORDER BY id DESC LIMIT %s",
            [conversation, 2 * TURNS + 1],
        )[::-1]
        out: list[dict] = []
        queries: list[dict] = []
        for asked, answered in zip(rows, rows[1:], strict=False):
            if (asked["role"], answered["role"]) != ("user", "assistant"):
                continue
            if not answered["content"]:
                continue
            out += [
                {"role": "user", "content": asked["content"]},
                {"role": "assistant", "content": answered["content"]},
            ]
            queries = [p["request"] for p in answered["parts"] if p.get("request")]
        if queries:
            question += (
                "\n\n(Context added by the system, not written by the user. The previous answer"
                f" used these queries: {queries[-3:]})"
            )
        return [*out, {"role": "user", "content": question}]

    def _answer(
        self,
        user: User,
        body: ChatBody,
        engine: Engine,
        ai_model: str,
        notes: str,
        locale: str | None,
    ) -> Iterator[dict]:
        conversation, question_id = self._start(user, body)
        history = self._history(conversation["id"], body.text)
        yield {"type": "start", "conversation": conversation, "question_id": question_id}

        parts: list[dict] = []
        started = time.monotonic()
        saved = False

        def save(status: str, usage: dict | None) -> dict:
            nonlocal saved
            saved = True
            if not any(p["type"] == "query" for p in parts) and engine.on_query:
                # Questions that led to no query show what the model is missing.
                engine.on_query(
                    {"error": parts[-1]["error"]["code"] if status == "error" else None}
                )
            usage = usage or {"input": 0, "cached": 0, "output": 0}
            ms = round((time.monotonic() - started) * 1000)
            last = max((i for i, p in enumerate(parts) if p["type"] != "text"), default=-1)
            content = "".join(p["text"] for p in parts[last + 1 :]).strip()
            row = self.store.rows(
                "INSERT INTO metriglot.messages"
                " (conversation_id, role, content, parts, status, usage, ms)"
                " SELECT id, 'assistant', %s, %s, %s, %s, %s FROM metriglot.conversations"
                " WHERE id = %s RETURNING id",
                [content, Jsonb(parts), status, Jsonb(usage), ms, conversation["id"]],
            )
            self.store.run(
                "INSERT INTO metriglot.usage (model_id, owner, name, ai_model, input_tokens,"
                " cached_tokens, output_tokens, status, ms)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [self.model_id, user.owner, user.name or user.username or "", ai_model]
                + [usage["input"], usage["cached"], usage["output"], status, ms],
            )
            return {"message_id": row[0]["id"] if row else None, "ms": ms, "usage": usage}

        try:
            for event in self.builder.assistant.answer(engine, history, locale, ai_model, notes):
                kind = event["type"]
                if kind == "text" and parts and parts[-1]["type"] == "text":
                    parts[-1]["text"] += event["text"]
                elif kind != "done":
                    part = {k: v for k, v in event.items() if k != "usage"}
                    if isinstance(part.get("error"), MetriglotError):
                        part["error"] = part["error"].to_dict(locale)
                    parts.append(part)
                if kind in ("done", "error"):
                    event = event | save(kind, event["usage"])
                yield event
        finally:
            if not saved:  # the reader stopped the answer or left
                save("stopped", None)

    def feedback(self, user: User, body: FeedbackBody, _locale: str | None) -> dict:
        changed = self.store.run(
            "UPDATE metriglot.messages m SET rating = %s, comment = %s, rated_at = now()"
            " FROM metriglot.conversations c WHERE m.id = %s AND m.role = 'assistant'"
            " AND c.id = m.conversation_id AND c.owner = %s",
            [body.rating, body.comment, body.message, user.owner],
        )
        if not changed:
            raise MetriglotError("NOT_FOUND")
        return {"ok": True}

    # --- reports: saved queries that always show current numbers ---------------------------------

    def reports(self, user: User, _body: None, _locale: str | None) -> dict:
        rows = self.store.rows(
            "SELECT id, title, author, shared, owner = %s AS mine, updated_at,"
            " jsonb_array_length(items) AS items FROM metriglot.reports"
            " WHERE model_id = %s AND (owner = %s OR shared) ORDER BY updated_at DESC LIMIT 200",
            [user.owner, self.model_id, user.owner],
        )
        return {"reports": rows}

    def _report(self, user: User, report: UUID, change: bool = False) -> dict:
        rows = self.store.rows(
            "SELECT id, title, author, shared, items, updated_at, owner = %s AS mine"
            " FROM metriglot.reports WHERE id = %s AND model_id = %s AND (owner = %s OR shared)",
            [user.owner, report, self.model_id, user.owner],
        )
        if not rows:
            raise MetriglotError("NOT_FOUND")
        if change and not (rows[0]["mine"] or user.is_admin):
            raise MetriglotError("FORBIDDEN")
        return rows[0]

    def save_report(self, user: User, body: ReportBody, _locale: str | None) -> dict:
        items = Jsonb([i.model_dump(mode="json", exclude_defaults=True) for i in body.items])
        shared = body.shared and user.role != "guest"
        if body.id:
            self._report(user, body.id, change=True)
            self.store.run(
                "UPDATE metriglot.reports SET title = %s, shared = %s, items = %s,"
                " updated_at = now() WHERE id = %s",
                [body.title, shared, items, body.id],
            )
            return {"id": body.id}
        author = user.name or user.username or ""
        saved = self.store.rows(
            "INSERT INTO metriglot.reports (model_id, owner, author, title, shared, items)"
            " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            [self.model_id, user.owner, author, body.title, shared, items],
        )[0]
        if user.role == "guest":
            self._forget_guests()
        return saved

    def report_items(self, user: User, body: IdBody, _locale: str | None) -> dict:
        """The saved queries without their numbers, to add another one."""
        return self._report(user, body.id)

    def run_report(self, user: User, body: ReportRunBody, locale: str | None) -> dict:
        """Current numbers, limited to what the reader may see, not what the author saw."""
        report = self._report(user, body.id)
        engine = self._engine(user, "report", None)
        out = []
        for item in report["items"]:
            request = Query.model_validate(item["request"])
            try:
                request = _in_period(engine, request, body)
                result = shown(engine, request, engine.query(request, locale), locale)
            except MetriglotError as e:
                result = {"error": e}
            out.append({"title": item["title"], "view": item.get("view")} | result)
        return report | {"items": item_requests(report["items"]), "results": out}

    def delete_report(self, user: User, body: IdBody, _locale: str | None) -> dict:
        self._report(user, body.id, change=True)
        self.store.run("DELETE FROM metriglot.reports WHERE id = %s", [body.id])
        return {"ok": True}

    # --- administration --------------------------------------------------------------------------

    def overview(self, _user: User, _body: None, locale: str | None) -> dict:
        model, zone = self.builder.engine.model, self.builder.engine.model.timezone
        rows, mine = self.store.rows, [self.model_id]
        measures = rows(
            "SELECT m AS id, count(*) AS n FROM metriglot.queries q,"
            " jsonb_array_elements_text(q.request -> 'measures') m"
            " WHERE model_id = %s AND at > now() - interval '30 days' AND source <> 'report'"
            " GROUP BY m ORDER BY n DESC LIMIT 8",
            mine,
        )
        labels = {m.id: pick(m.label, locale, model.default_locale) for m in model.measures}
        return {
            "totals": rows(
                "SELECT count(*) AS questions, count(DISTINCT owner) AS people,"
                " count(*) FILTER (WHERE status = 'error') AS failed,"
                " coalesce(sum(input_tokens + output_tokens), 0) AS tokens,"
                " percentile_cont(0.5) WITHIN GROUP (ORDER BY ms) AS ms"
                " FROM metriglot.usage WHERE model_id = %s AND at > now() - interval '30 days'",
                mine,
            )[0]
            | rows(
                "SELECT count(*) FILTER (WHERE rating > 0) AS helpful,"
                " count(*) FILTER (WHERE rating < 0) AS unhelpful"
                " FROM metriglot.messages WHERE rated_at > now() - interval '30 days'"
            )[0],
            "days": rows(
                "SELECT d::date AS day, count(u.id) AS questions,"
                " count(DISTINCT u.owner) AS people,"
                " coalesce(sum(u.input_tokens + u.output_tokens), 0) AS tokens"
                " FROM generate_series((now() AT TIME ZONE %s)::date - 29,"
                " (now() AT TIME ZONE %s)::date, interval '1 day') d"
                " LEFT JOIN metriglot.usage u ON (u.at AT TIME ZONE %s)::date = d::date"
                " AND u.model_id = %s GROUP BY d ORDER BY d",
                [zone, zone, zone, self.model_id],
            ),
            "people": rows(
                "SELECT CASE WHEN left(owner, 6) = 'guest:' THEN 'guest' ELSE max(name) END"
                " AS name,"
                " count(*) AS questions, sum(input_tokens + output_tokens) AS tokens"
                " FROM metriglot.usage WHERE model_id = %s AND at > now() - interval '30 days'"
                " GROUP BY CASE WHEN left(owner, 6) = 'guest:' THEN 'guest' ELSE owner END,"
                " left(owner, 6) = 'guest:' ORDER BY questions DESC LIMIT 10",
                mine,
            ),
            "measures": [m | {"label": labels.get(m["id"]) or m["id"]} for m in measures],
            "unanswered": rows(
                "SELECT question, max(at) AS at, count(*) AS n FROM metriglot.queries"
                " WHERE model_id = %s AND source = 'page' AND request IS NULL AND error IS NULL"
                " AND question IS NOT NULL GROUP BY question ORDER BY max(at) DESC LIMIT 10",
                mine,
            ),
        }

    def list_feedback(self, _user: User, _body: None, _locale: str | None) -> dict:
        rows = self.store.rows(
            "SELECT m.id, m.rating, m.comment, m.rated_at, m.content AS answer, m.parts,"
            " coalesce(u.name, left(c.owner, 5)) AS name,"
            " (SELECT q.content FROM metriglot.messages q WHERE q.conversation_id = c.id"
            "  AND q.id < m.id AND q.role = 'user' ORDER BY q.id DESC LIMIT 1) AS question"
            " FROM metriglot.messages m JOIN metriglot.conversations c ON c.id = m.conversation_id"
            " LEFT JOIN metriglot.users u ON c.owner = 'user:' || u.id"
            " WHERE m.rating <> 0 AND c.model_id = %s ORDER BY m.rated_at DESC LIMIT 100",
            [self.model_id],
        )
        return {"feedback": rows}

    def users(self, _user: User, _body: None, _locale: str | None) -> dict:
        return {"users": self.accounts.users(), "logins": list(self.builder.logins)}

    def save_user(self, user: User, body: UserBody, locale: str | None) -> dict:
        if body.login not in self.builder.logins:
            raise MetriglotError("UNKNOWN_LOGIN", login=body.login)
        if user.owner == f"user:{body.id}" and (body.role != "admin" or not body.active):
            raise MetriglotError("OWN_ACCOUNT")
        values = body.model_dump(exclude={"id", "password"})
        self.accounts.save(body.id, body.password, values)
        return self.users(user, None, locale)

    def change_password(self, user: User, body: PasswordBody, _locale: str | None) -> dict:
        self.accounts.change_password(user, body.current, body.new)
        return {"ok": True}

    def get_settings(self, _user: User, _body: None, _locale: str | None) -> dict:
        assistant = self.builder.assistant
        settings = self.settings()
        out = settings.model_dump() | {"models": [], "service": None}
        if assistant:
            host = assistant.client.base_url.host
            out |= {"models": assistant.models, "service": host}
            out["model"] = self._ai_model(settings, None)
        return out

    def save_settings(self, user: User, body: SettingsBody, locale: str | None) -> dict:
        starters = [s.strip()[:200] for s in body.starters if s.strip()]
        clean = body.model_copy(update={"starters": starters})
        self.store.set_setting("workspace", clean.model_dump())
        return self.get_settings(user, None, locale)

    def test_ai(self, _user: User, body: ModelBody, _locale: str | None) -> dict:
        assistant = self.builder.assistant
        if not assistant or body.model not in assistant.models:
            raise MetriglotError("AI_NOT_SET_UP")
        started = time.monotonic()
        assistant.test(body.model)
        return {"ms": round((time.monotonic() - started) * 1000)}

    # --- one entry point -------------------------------------------------------------------------

    def endpoints(self) -> dict[str, tuple[type[_Body] | None, Callable, str]]:
        """Path -> request schema, function, and the least role that may call it."""
        return {
            "conversations": (None, self.conversations, "guest"),
            "conversation": (IdBody, self.messages, "guest"),
            "conversation/change": (ConversationBody, self.change_conversation, "guest"),
            "conversation/delete": (IdBody, self.delete_conversation, "guest"),
            "feedback": (FeedbackBody, self.feedback, "guest"),
            "reports": (None, self.reports, "guest"),
            "report": (IdBody, self.report_items, "guest"),
            "report/run": (ReportRunBody, self.run_report, "guest"),
            "report/save": (ReportBody, self.save_report, "guest"),
            "report/delete": (IdBody, self.delete_report, "guest"),
            "password": (PasswordBody, self.change_password, "member"),
            "admin/overview": (None, self.overview, "admin"),
            "admin/feedback": (None, self.list_feedback, "admin"),
            "admin/users": (None, self.users, "admin"),
            "admin/user/save": (UserBody, self.save_user, "admin"),
            "admin/settings": (None, self.get_settings, "admin"),
            "admin/settings/save": (SettingsBody, self.save_settings, "admin"),
            "admin/ai/test": (ModelBody, self.test_ai, "admin"),
        }


def _in_period(engine: Engine, request: Query, body: ReportRunBody) -> Query:
    """The same query for the dates the reader chose, if its measures have dates."""
    model = engine.model
    bases = [b for m in request.measures for b in model.base_measures(m)]
    if not (body.start or body.end) or not all(model.get_table(b.table).time_field for b in bases):
        return request
    grain = request.time.grain if request.time else None
    period = TimeRange(start=body.start, end=body.end, grain=grain)
    return request.model_copy(update={"time": period})


def require(user: User | None, role: str) -> User:
    if user is None or (user.role == "guest" and role != "guest"):
        raise MetriglotError("SIGN_IN_REQUIRED")
    if LEVELS[user.role] < LEVELS[role]:
        raise MetriglotError("FORBIDDEN")
    return user


def item_requests(items: list[dict]) -> list[dict]:
    return [{k: v for k, v in i.items() if k in ("title", "request", "view")} for i in items]
