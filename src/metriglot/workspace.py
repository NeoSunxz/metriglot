"""What people do in the web app: conversations, dashboards, reports, feedback, administration.

`builder.py` holds the modelling part. `routes.py` serves both over HTTP.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator
from typing import Literal
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import Field

from .accounts import Accounts, User
from .answers import Answer, Answers
from .assistant import Written
from .attachments import (
    AT_ONCE,
    AttachBody,
    Attachments,
    described,
    picture_block,
)
from .builder import Builder, _Body
from .dashboards import DashboardBody, Item, RunBody, Settings, ValuesBody, run
from .engine import Engine
from .i18n import MetriglotError, pick
from .reports import FigureBody, LinkBody, ReportBody, Reports, ShareBody
from .results import values

TURNS = 10  # earlier questions the AI remembers
FAVORITES = 100  # of one person
GUEST_DAYS = 7
GUEST_KEPT = 500  # dashboards, and as many reports, of all visitors together
REMEMBERED = 6000  # characters of an earlier answer
MARK = re.compile(r"\[\[r\d+[^\]]*\]\]\s*")  # where an answer shows a result
LEVELS = {"guest": 0, "member": 1, "admin": 2}


class ChatBody(_Body):
    text: str = Field(min_length=1, max_length=4000)
    conversation: UUID | None = None
    replace: int | None = None  # ask again from this message on
    attachments: list[UUID] = Field(default=[], max_length=AT_ONCE)
    login: str | None = None
    model: str | None = None


class IdBody(_Body):
    id: UUID


class FavoriteBody(_Body):
    text: str = Field(min_length=1, max_length=4000)
    on: bool


class CopyBody(_Body):
    id: UUID
    title: str = Field(min_length=1, max_length=200)


class ConversationBody(_Body):
    id: UUID
    title: str | None = Field(default=None, min_length=1, max_length=200)
    pinned: bool | None = None
    unread: bool | None = None


class FeedbackBody(_Body):
    message: int
    rating: Literal[-1, 0, 1]
    comment: str = Field(default="", max_length=1000)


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
    daily_tokens: int = Field(default=3_000_000, ge=0)  # of one member, 0 is without limit
    public_links: bool = False  # whether members may share reports with people without an account
    notes: str = Field(default="", max_length=8000)
    starters: list[str] = Field(default=[], max_length=8)


class ModelBody(_Body):
    model: str


class Workspace:
    def __init__(self, builder: Builder) -> None:
        self.builder, self.store = builder, builder.store
        self.answers = Answers()
        self.accounts = Accounts(builder.store, builder.password, builder.demo)
        self.attachments = Attachments(builder.store, builder.engine.model.id)
        self.reports = Reports(
            builder.store, builder.engine.model.id, lambda user: self._engine(user, "report", None)
        )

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
            default, choices = self._ai_models(settings, user)
            ai = {"model": default, "models": choices}
        return out | {
            "user": {"role": user.role, "name": user.name, "username": user.username},
            "can_attach": user.role != "guest",
            "can_link": self._may_link(user, settings),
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

    def _ai_models(self, settings: SettingsBody, user: User) -> tuple[str, list[dict]]:
        """The default, and what this user may choose from. Some models cost a hundred times as
        much as others, so only administrators get all of them."""
        models = self.builder.assistant.models()
        known = [m["id"] for m in models]
        default = settings.model if settings.model in known else known[0]
        models = [m | {"images": self.builder.assistant.sees(m["id"])} for m in models]
        if user.is_admin:
            return default, models
        member = user.role != "guest"
        return default, [m for m in models if m["id"] == default or member and m["recommended"]]

    def _engine(self, user: User, source: str, login: str | None, question: str = "") -> Engine:
        if not user.may_choose_login:
            login = user.login
        return self.builder.engine_for(source, user.username, login or user.login, question)

    # --- conversations -------------------------------------------------------------------------

    def conversations(self, user: User, _body: None, _locale: str | None) -> dict:
        rows = self.store.rows(
            "SELECT id, title, pinned, unread, updated_at FROM metriglot.conversations"
            " WHERE owner = %s AND model_id = %s ORDER BY pinned DESC, updated_at DESC LIMIT 200",
            [user.owner, self.model_id],
        )
        return {"conversations": [r | {"running": r["id"] in self.answers} for r in rows]}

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
        running = body.id in self.answers  # asked first, so that no answer falls in between
        self.store.run(
            "UPDATE metriglot.conversations SET unread = false WHERE id = %s AND unread", [body.id]
        )
        rows = self.store.rows(
            "SELECT id, role, content, parts, status, usage, ms, rating, comment, created_at"
            " FROM metriglot.messages WHERE conversation_id = %s ORDER BY id",
            [body.id],
        )
        return {"conversation": found, "messages": rows, "running": running}

    def change_conversation(self, user: User, body: ConversationBody, _locale: str | None) -> dict:
        self._conversation(user, body.id)
        self.store.run(
            "UPDATE metriglot.conversations SET title = coalesce(%s, title),"
            " pinned = coalesce(%s, pinned), unread = coalesce(%s, unread) WHERE id = %s",
            [body.title, body.pinned, body.unread, body.id],
        )
        return {"ok": True}

    def delete_conversation(self, user: User, body: IdBody, _locale: str | None) -> dict:
        self._conversation(user, body.id)
        self.answers.stop(body.id)
        self.store.run("DELETE FROM metriglot.conversations WHERE id = %s", [body.id])
        return {"ok": True}

    def ask(self, user: User, body: ChatBody, locale: str | None) -> Answer:
        """Start an answer that goes on by itself."""
        return self.answers.start(self.chat(user, body, locale))

    def watch(self, user: User, conversation: UUID) -> Answer:
        self._conversation(user, conversation)
        if answer := self.answers.get(conversation):
            return answer
        raise MetriglotError("NOT_FOUND")

    def stop(self, user: User, body: IdBody, _locale: str | None) -> dict:
        self._conversation(user, body.id)
        self.answers.stop(body.id)
        return {"ok": True}

    def chat(self, user: User, body: ChatBody, locale: str | None) -> Iterator[dict]:
        """Check the request now. The answer is written while the returned events are read."""
        if not self.builder.assistant:
            raise MetriglotError("AI_NOT_SET_UP")
        if body.conversation:
            self._conversation(user, body.conversation)
            if body.conversation in self.answers:
                raise MetriglotError("ALREADY_ANSWERING")
        settings = self.settings()
        self._check_limit(user, settings)
        engine = self._engine(user, "page", body.login, body.text)
        ai_model, choices = self._ai_models(settings, user)
        if any(m["id"] == body.model for m in choices):
            ai_model = body.model
        files = self.attachments.parts(user, body.attachments)
        if any(f["type"] == "image" for f in files) and not self.builder.assistant.sees(ai_model):
            raise MetriglotError("AI_CANNOT_SEE")
        return self._answer(user, body, files, engine, ai_model, settings.notes, locale)

    def _check_limit(self, user: User, settings: SettingsBody) -> None:
        if user.is_admin:
            return
        guest = user.role == "guest"
        # All visitors of a demo share one limit. Members have one each.
        who = "left(owner, 6) = %s" if guest else "owner = %s"
        limit = self.builder.daily_questions if guest else settings.daily_questions
        asked = self.store.rows(
            "SELECT count(*) AS n, coalesce(sum(input_tokens + output_tokens), 0) AS tokens"
            " FROM metriglot.usage"
            f" WHERE at > now() - interval '1 day' AND {who}",
            ["guest:" if guest else user.owner],
        )
        if asked[0]["n"] >= limit:
            raise MetriglotError("AI_LIMIT_REACHED", limit=limit)
        if not guest and settings.daily_tokens and asked[0]["tokens"] >= settings.daily_tokens:
            raise MetriglotError("AI_TOKENS_USED_UP", limit=f"{settings.daily_tokens:,}")

    def _start(self, user: User, body: ChatBody, files: list[dict]) -> tuple[dict, int]:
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
            "INSERT INTO metriglot.messages (conversation_id, role, content, parts)"
            " VALUES (%s, 'user', %s, %s) RETURNING id",
            [found[0]["id"], body.text, Jsonb(files)],
        )
        if files:
            self.attachments.keep(found[0]["id"], body.attachments)
        return found[0], question[0]["id"]

    def _forget_guests(self) -> None:
        """Nothing limits how many visitors come, so what they leave behind must not pile up."""
        for table in ("conversations", "dashboards", "reports", "favorites"):
            self.store.run(
                f"DELETE FROM metriglot.{table} WHERE left(owner, 6) = 'guest:'"
                " AND updated_at < now() - %s * interval '1 day'",
                [GUEST_DAYS],
            )
        for table in ("dashboards", "reports"):
            self.store.run(
                f"DELETE FROM metriglot.{table} WHERE id IN (SELECT id FROM metriglot.{table}"
                " WHERE left(owner, 6) = 'guest:' ORDER BY updated_at DESC OFFSET %s)",
                [GUEST_KEPT],
            )

    def _history(
        self, user: User, conversation: UUID, question: str, sees: bool
    ) -> tuple[list[dict], dict | None, dict[str, dict]]:
        """Earlier turns that got an answer, and what they queried, so follow-ups make sense.
        Also the last report, which a follow-up may change, and the attached tables."""
        rows = self.store.rows(
            "SELECT role, content, parts FROM metriglot.messages WHERE conversation_id = %s"
            " ORDER BY id DESC LIMIT %s",
            [conversation, 2 * TURNS + 1],
        )[::-1]
        out: list[dict] = []
        queries: list[dict] = []
        report = None
        files = [p for r in rows if r["role"] == "user" for p in r["parts"]]
        loaded = self.attachments.load([p["id"] for p in files])
        tables = {}
        for p in files:
            if p["type"] == "table" and p["id"] in loaded:
                tables[f"t{len(tables) + 1}"] = loaded[p["id"]]
        ids = {found["id"]: name for name, found in tables.items()}

        def asking(row: dict, text: str, now: bool) -> str | list[dict]:
            """The question with its files. Earlier ones are only mentioned, or cut short."""
            blocks = []
            for p in row["parts"]:
                if p["id"] in ids:
                    blocks.append(described(ids[p["id"]], loaded[p["id"]], *([] if now else [5])))
                elif p["id"] in loaded and now and sees:
                    blocks.append(picture_block(loaded[p["id"]]))
                else:
                    blocks.append(f"(The user attached a picture here: {p['name']})")
            out = [{"type": "text", "text": b} if isinstance(b, str) else b for b in blocks]
            return [*out, {"type": "text", "text": text}] if out else text

        for asked, answered in zip(rows, rows[1:], strict=False):
            if (asked["role"], answered["role"]) != ("user", "assistant"):
                continue
            text = MARK.sub("", answered["content"]).strip()
            if not text:
                continue
            out += [
                {"role": "user", "content": asking(asked, asked["content"], now=False)},
                {"role": "assistant", "content": text[:REMEMBERED]},
            ]
            queries = [
                p["request"] for p in answered["parts"] if p.get("request", {}).get("measures")
            ]
            report = next((p["id"] for p in answered["parts"] if p["type"] == "report"), report)
        if queries:
            question += (
                "\n\n(Context added by the system, not written by the user. The previous answer"
                f" used these queries: {queries[-3:]})"
            )
        found = self.reports.own(user, report) if report else None
        if found:
            written = {k: found[k] for k in ("title", "start", "end", "summary", "sections")}
            question += (
                "\n\n(Context added by the system. The last report of this conversation. If the"
                " user wants to change it, query only what is missing, then call write_report with"
                " replaces_last and the complete new version. Its figures can keep their results,"
                f" which still exist: {written})"
            )
        out.append({"role": "user", "content": asking(rows[-1], question, now=True)})
        return out, found, tables

    def _answer(
        self,
        user: User,
        body: ChatBody,
        files: list[dict],
        engine: Engine,
        ai_model: str,
        notes: str,
        locale: str | None,
    ) -> Iterator[dict]:
        conversation, question_id = self._start(user, body, files)
        sees = self.builder.assistant.sees(ai_model)
        history, last, tables = self._history(user, conversation["id"], body.text, sees)
        yield {"type": "start", "conversation": conversation, "question_id": question_id}

        parts: list[dict] = []
        started = time.monotonic()
        saved = False
        report = None

        def write(written: Written, results: dict) -> dict:
            nonlocal report
            content = written.model_dump(exclude={"replaces_last"})
            old = report or (last if written.replaces_last else None)
            if old:  # another version, or the AI read its draft again and improved it
                better = ReportBody.model_validate(content | {"id": old["id"]})
                report = self.reports.save(user, better, results, keep=not report)
                return {"id": str(report["id"]), "title": report["title"]}
            # Kept to ask for it again. A follow-up means nothing without its conversation.
            asked = "" if body.conversation else body.text
            report = self.reports.add(user, written, results, asked, ai_model)
            return {"id": str(report["id"]), "title": report["title"]}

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
            answer = self.builder.assistant.answer(
                engine,
                history,
                locale,
                ai_model,
                notes,
                write,
                str(conversation["id"]),
                last["results"] if last else None,
                tables,
                bool(files or tables),
            )
            for event in answer:
                kind = event["type"]
                if kind == "writing":
                    yield event
                    continue
                if kind in ("text", "thinking") and parts and parts[-1]["type"] == kind:
                    parts[-1]["text"] += event["text"]
                elif kind == "thought":
                    parts[-1]["ms"] = event["ms"]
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

    def favorites(self, user: User, _body: None, _locale: str | None) -> dict:
        rows = self.store.rows(
            "SELECT id, text FROM metriglot.favorites WHERE owner = %s AND model_id = %s"
            " ORDER BY id DESC",
            [user.owner, self.model_id],
        )
        return {"favorites": rows}

    def change_favorite(self, user: User, body: FavoriteBody, locale: str | None) -> dict:
        mine = [user.owner, self.model_id, body.text.strip()]
        if not body.on:
            self.store.run(
                "DELETE FROM metriglot.favorites WHERE owner = %s AND model_id = %s AND text = %s",
                mine,
            )
        elif len(self.favorites(user, None, locale)["favorites"]) >= FAVORITES:
            raise MetriglotError("TOO_MANY_FAVORITES", limit=FAVORITES)
        else:
            self.store.run(
                "INSERT INTO metriglot.favorites (owner, model_id, text) VALUES (%s, %s, %s)"
                " ON CONFLICT DO NOTHING",
                mine,
            )
        return self.favorites(user, None, locale)

    # --- dashboards: saved queries that always show current numbers ------------------------------

    def dashboards(self, user: User, _body: None, _locale: str | None) -> dict:
        rows = self.store.rows(
            "SELECT id, title, author, shared, owner = %s AS mine, updated_at,"
            " jsonb_array_length(items) AS items FROM metriglot.dashboards"
            " WHERE model_id = %s AND (owner = %s OR shared) ORDER BY updated_at DESC LIMIT 200",
            [user.owner, self.model_id, user.owner],
        )
        return {"dashboards": rows}

    def _dashboard(self, user: User, dashboard: UUID, change: bool = False) -> dict:
        rows = self.store.rows(
            "SELECT id, title, author, shared, items, settings, updated_at, owner = %s AS mine"
            " FROM metriglot.dashboards"
            " WHERE id = %s AND model_id = %s AND (owner = %s OR shared)",
            [user.owner, dashboard, self.model_id, user.owner],
        )
        if not rows:
            raise MetriglotError("NOT_FOUND")
        if change and not (rows[0]["mine"] or user.is_admin):
            raise MetriglotError("FORBIDDEN")
        return rows[0]

    def save_dashboard(self, user: User, body: DashboardBody, _locale: str | None) -> dict:
        items = Jsonb([i.model_dump(mode="json", exclude_defaults=True) for i in body.items])
        settings = Jsonb(body.settings.model_dump(mode="json", exclude_defaults=True))
        shared = body.shared and user.role != "guest"
        if body.id:
            self._dashboard(user, body.id, change=True)
            self.store.run(
                "UPDATE metriglot.dashboards SET title = %s, shared = %s, items = %s,"
                " settings = %s, updated_at = now() WHERE id = %s",
                [body.title, shared, items, settings, body.id],
            )
            return {"id": body.id}
        author = user.name or user.username or ""
        saved = self.store.rows(
            "INSERT INTO metriglot.dashboards (model_id, owner, author, title, shared, items,"
            " settings) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            [self.model_id, user.owner, author, body.title, shared, items, settings],
        )[0]
        if user.role == "guest":
            self._forget_guests()
        return saved

    def get_dashboard(self, user: User, body: IdBody, _locale: str | None) -> dict:
        """The saved cards without their numbers."""
        return self._dashboard(user, body.id)

    def run_dashboard(self, user: User, body: RunBody, locale: str | None) -> dict:
        """Current numbers, limited to what the reader may see, not what the author saw."""
        saved = self._dashboard(user, body.id) if body.id else {"items": [], "settings": {}}
        items = body.items
        if items is None:
            items = [Item.model_validate(i) for i in saved["items"]]
        settings = body.settings or Settings.model_validate(saved["settings"])
        return run(self._engine(user, "dashboard", None), items, settings, locale)

    def filter_values(self, user: User, body: ValuesBody, locale: str | None) -> dict:
        return {"values": values(self._engine(user, "dashboard", None), body.field, locale)}

    def delete_dashboard(self, user: User, body: IdBody, _locale: str | None) -> dict:
        self._dashboard(user, body.id, change=True)
        self.store.run("DELETE FROM metriglot.dashboards WHERE id = %s", [body.id])
        return {"ok": True}

    # --- reports: documents whose numbers stay as they were --------------------------------------

    def save_report(self, user: User, body: ReportBody, _locale: str | None) -> dict:
        saved = self.reports.save(user, body)
        if user.role == "guest" and body.id is None:
            self._forget_guests()
        return saved

    @staticmethod
    def _may_link(user: User, settings: SettingsBody) -> bool:
        return user.is_admin or (user.role == "member" and settings.public_links)

    def link_report(self, user: User, body: LinkBody, _locale: str | None) -> dict:
        return self.reports.link(user, body, self._may_link(user, self.settings()))

    def open_link(self, token: str) -> dict:
        return self.reports.open(token, self.settings().public_links)

    # --- administration --------------------------------------------------------------------------

    def overview(self, _user: User, _body: None, locale: str | None) -> dict:
        model, zone = self.builder.engine.model, self.builder.engine.model.timezone
        rows, mine = self.store.rows, [self.model_id]
        measures = rows(
            "SELECT m AS id, count(*) AS n FROM metriglot.queries q,"
            " jsonb_array_elements_text(q.request -> 'measures') m"
            " WHERE model_id = %s AND at > now() - interval '30 days'"
            " AND source NOT IN ('report', 'dashboard')"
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

    def get_settings(self, user: User, _body: None, _locale: str | None) -> dict:
        assistant = self.builder.assistant
        settings = self.settings()
        out = settings.model_dump() | {"models": [], "service": None}
        if assistant:
            host = assistant.client.base_url.host
            out["service"] = host
            out["model"], out["models"] = self._ai_models(settings, user)
        return out

    def save_settings(self, user: User, body: SettingsBody, locale: str | None) -> dict:
        starters = [s.strip()[:200] for s in body.starters if s.strip()]
        clean = body.model_copy(update={"starters": starters})
        self.store.set_setting("workspace", clean.model_dump())
        return self.get_settings(user, None, locale)

    def test_ai(self, _user: User, body: ModelBody, _locale: str | None) -> dict:
        assistant = self.builder.assistant
        if not assistant or all(m["id"] != body.model for m in assistant.models()):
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
            "chat/stop": (IdBody, self.stop, "guest"),
            "attachment/add": (
                AttachBody,
                lambda user, b, _: self.attachments.add(user, b),
                "member",
            ),
            "favorites": (None, self.favorites, "guest"),
            "favorite": (FavoriteBody, self.change_favorite, "guest"),
            "feedback": (FeedbackBody, self.feedback, "guest"),
            "dashboards": (None, self.dashboards, "guest"),
            "dashboard": (IdBody, self.get_dashboard, "guest"),
            "dashboard/run": (RunBody, self.run_dashboard, "guest"),
            "dashboard/values": (ValuesBody, self.filter_values, "guest"),
            "dashboard/save": (DashboardBody, self.save_dashboard, "guest"),
            "dashboard/delete": (IdBody, self.delete_dashboard, "guest"),
            "reports": (None, lambda user, _, __: self.reports.list(user), "guest"),
            "report": (IdBody, lambda user, b, _: self.reports.get(user, b.id), "guest"),
            "report/save": (ReportBody, self.save_report, "guest"),
            "report/figure": (FigureBody, self.reports.figure, "guest"),
            "report/share": (ShareBody, lambda user, b, _: self.reports.share(user, b), "member"),
            "report/link": (LinkBody, self.link_report, "member"),
            "report/undo": (IdBody, lambda user, b, _: self.reports.undo(user, b.id), "guest"),
            "report/copy": (
                CopyBody,
                lambda user, b, _: self.reports.copy(user, b.id, b.title),
                "guest",
            ),
            "report/delete": (IdBody, lambda user, b, _: self.reports.delete(user, b.id), "guest"),
            "password": (PasswordBody, self.change_password, "member"),
            "admin/overview": (None, self.overview, "admin"),
            "admin/feedback": (None, self.list_feedback, "admin"),
            "admin/users": (None, self.users, "admin"),
            "admin/user/save": (UserBody, self.save_user, "admin"),
            "admin/settings": (None, self.get_settings, "admin"),
            "admin/settings/save": (SettingsBody, self.save_settings, "admin"),
            "admin/ai/test": (ModelBody, self.test_ai, "admin"),
        }


def require(user: User | None, role: str) -> User:
    if user is None or (user.role == "guest" and role != "guest"):
        raise MetriglotError("SIGN_IN_REQUIRED")
    if LEVELS[user.role] < LEVELS[role]:
        raise MetriglotError("FORBIDDEN")
    return user
