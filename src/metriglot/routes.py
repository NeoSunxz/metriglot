"""Serves the web app: sign-in, its JSON API and the pages.

Administrators can change everything, members ask questions with the rights of their own database
login. In demo mode, visitors may ask and try model changes without an account. Their model
changes stay in the browser and are limited to the published tables.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from importlib import resources

from anyio import CapacityLimiter, sleep, to_thread
from mcp.server import MCPServer
from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse

from .accounts import GUEST_SECONDS, ROOT, SESSION_SECONDS, User
from .answers import Answer
from .attachments import MAX_BODY as MAX_FILE
from .builder import Builder, dumps, parse_body
from .i18n import MetriglotError
from .reports import OpenBody
from .sheets import SheetBody, write_sheet
from .workspace import ChatBody, IdBody, Workspace, require

COOKIE = "metriglot_session"
MAX_BODY = 512 * 1024
LARGER = {"attachment/add": MAX_FILE, "excel": 4 * 1024 * 1024}
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TYPES = {"js": "text/javascript", "css": "text/css", "svg": "image/svg+xml", "woff2": "font/woff2"}
STATUS = {
    "SIGN_IN_REQUIRED": 401,
    "WRONG_PASSWORD": 401,
    "FORBIDDEN": 403,
    "NOT_FOUND": 404,
    "LINK_ENDED": 404,
}
NOT_BUILT = "The pages are not built yet. In frontend/ run: npm ci && npm run build"
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(default=ROOT, max_length=80)
    password: str = Field(max_length=500)


class LogoutBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


def add_routes(server: MCPServer, builder: Builder) -> None:
    workspace = Workspace(builder)
    accounts = workspace.accounts
    # Slow queries from visitors must not use up every worker thread.
    limiter = CapacityLimiter(8)

    def signed_in(response: Response, owner: str, seconds: int = SESSION_SECONDS) -> Response:
        response.set_cookie(
            COOKIE,
            accounts.cookie(owner, seconds),
            max_age=seconds,
            httponly=True,
            samesite="strict",
            secure=builder.secure_cookie,
        )
        return response

    def route(
        path: str, method: str, call: Callable[[bytes, User | None, str | None], dict | Response]
    ) -> None:
        @server.custom_route(f"/api/{path}", methods=[method])
        async def handler(request: Request) -> Response:
            locale = request_locale(request)
            try:
                body = await _read(request, LARGER.get(path)) if method == "POST" else b""

                def work() -> dict | Response:
                    return call(body, accounts.user(request.cookies.get(COOKIE)), locale)

                data = await to_thread.run_sync(work, limiter=limiter)
                return data if isinstance(data, Response) else _json(data, locale)
            except MetriglotError as e:
                return _json({"error": e}, locale, STATUS.get(e.code, 400))

    def login(body: bytes, _user: User | None, locale: str | None) -> Response:
        data = parse_body(LoginBody, body)
        return signed_in(
            _json({"ok": True}, locale), accounts.sign_in(data.username, data.password)
        )

    def logout(body: bytes, _user: User | None, locale: str | None) -> Response:
        parse_body(LogoutBody, body)
        response = _json({"ok": True}, locale)
        response.delete_cookie(
            COOKIE, httponly=True, samesite="strict", secure=builder.secure_cookie
        )
        return response

    def me(_body: bytes, user: User | None, locale: str | None) -> Response | dict:
        if user or not builder.demo:
            return workspace.me(user, locale)
        # Visitors of a demo get their own conversations without an account.
        guest = accounts.new_guest()
        return signed_in(_json(workspace.me(guest, locale), locale), guest.owner, GUEST_SECONDS)

    def modelling(path: str, admin_only: bool) -> Callable:
        def call(body: bytes, user: User | None, _locale: str | None) -> dict:
            if admin_only or not builder.demo:
                require(user, "admin")
            return builder.call(path, body, bool(user and user.is_admin))

        return call

    def product(schema: type[BaseModel] | None, function: Callable, role: str) -> Callable:
        def call(body: bytes, user: User | None, locale: str | None) -> dict:
            person = require(user, role)
            return function(person, parse_body(schema, body) if schema else None, locale)

        return call

    route("login", "POST", login)
    route("logout", "POST", logout)
    route("me", "GET", me)

    def excel(body: bytes, user: User | None, _locale: str | None) -> Response:
        """What the browser shows, as a file. The browser cannot write one itself."""
        require(user, "guest")
        content = write_sheet(parse_body(SheetBody, body))
        return Response(content, media_type=EXCEL, headers=HEADERS)

    route("excel", "POST", excel)

    def public(body: bytes, _user: User | None, _locale: str | None) -> dict:
        """Who has the link needs no account. The token is in the body, so no log keeps it."""
        return workspace.open_link(parse_body(OpenBody, body).token)

    route("public/report", "POST", public)

    @server.custom_route("/api/attachment/{id:uuid}", methods=["GET"])
    async def picture(request: Request) -> Response:
        locale = request_locale(request)

        def find() -> tuple[bytes, str]:
            user = require(accounts.user(request.cookies.get(COOKIE)), "guest")
            return workspace.attachments.picture(user, request.path_params["id"])

        try:
            content, kind = await to_thread.run_sync(find, limiter=limiter)
        except MetriglotError as e:
            return _json({"error": e}, locale, STATUS.get(e.code, 400))
        headers = HEADERS | {"Cache-Control": "private, max-age=86400"}
        return Response(content, media_type=kind, headers=headers)

    for path, (schema, _, admin_only) in builder.endpoints().items():
        route(path, "POST" if schema else "GET", modelling(path, admin_only))
    for path, (schema, function, role) in workspace.endpoints().items():
        call = product(schema, function, role)
        if path == "password":
            # The old session ends with the old password, so this browser gets a new one.
            def call(body, user, locale, change=call):  # noqa: B008
                return signed_in(_json(change(body, user, locale), locale), user.owner)

        route(path, "POST" if schema else "GET", call)

    def answering(path: str, schema: type[BaseModel], find: Callable) -> None:
        """One JSON object per line, sent as the answer is written. It goes on without readers."""

        @server.custom_route(f"/api/{path}", methods=["POST"])
        async def handler(request: Request) -> Response:
            locale = request_locale(request)
            try:
                body = parse_body(schema, await _read(request))

                def begin() -> Answer:
                    user = require(accounts.user(request.cookies.get(COOKIE)), "guest")
                    return find(user, body, locale)

                answer = await to_thread.run_sync(begin, limiter=limiter)
            except MetriglotError as e:
                return _json({"error": e}, locale, STATUS.get(e.code, 400))

            async def lines() -> AsyncIterator[str]:
                sent = 0
                while True:
                    done = answer.done  # asked first, so that no event falls in between
                    new = answer.events[sent:]
                    sent += len(new)
                    if new:
                        yield "".join(dumps(e, locale) + "\n" for e in new)
                    elif done:
                        return
                    await sleep(0.04)

            headers = HEADERS | {"X-Accel-Buffering": "no"}
            return StreamingResponse(lines(), media_type="application/x-ndjson", headers=headers)

    answering("chat", ChatBody, workspace.ask)
    answering("chat/watch", IdBody, lambda user, b, _: workspace.watch(user, b.id))

    _add_pages(server)


def _add_pages(server: MCPServer) -> None:
    package = resources.files("metriglot")

    def static(path: str, content: bytes, kind: str, headers: dict[str, str] = HEADERS) -> None:
        @server.custom_route(path, methods=["GET"])
        async def serve(request: Request) -> Response:
            return Response(content, media_type=kind, headers=headers)

    # The app, built from frontend/ into app/. File names in assets/ change with their content.
    app = package / "app"
    if (app / "index.html").is_file():
        static("/", (app / "index.html").read_bytes(), "text/html")
        lasting = HEADERS | {"Cache-Control": "public, max-age=31536000, immutable"}
        for file in (app / "assets").iterdir():
            kind = TYPES[file.name.rpartition(".")[2]]
            static(f"/assets/{file.name}", file.read_bytes(), kind, lasting)
        static("/icon.svg", (app / "icon.svg").read_bytes(), "image/svg+xml")
    else:
        static("/", NOT_BUILT.encode(), "text/html")

    # The model builder, shown inside the app.
    web = package / "web"
    messages = {
        f.name.removesuffix(".json"): json.loads(f.read_text(encoding="utf-8"))
        for f in (web / "i18n").iterdir()
    }
    framed = HEADERS | {
        "Content-Security-Policy": HEADERS["Content-Security-Policy"].replace(
            "frame-ancestors 'none'", "frame-ancestors 'self'"
        )
    }
    static("/model/", (web / "index.html").read_bytes(), "text/html", framed)
    texts = json.dumps(messages, ensure_ascii=False).encode()
    static("/model/i18n.json", texts, "application/json")
    static("/model/app.js", (web / "app.js").read_bytes(), "text/javascript")
    static("/model/style.css", (web / "style.css").read_bytes(), "text/css")


def request_locale(request: Request) -> str | None:
    return request.headers.get("accept-language", "").split(",")[0].split(";")[0].strip() or None


async def _read(request: Request, limit: int | None = None) -> bytes:
    # A JSON content type cannot be sent by another site's form.
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise MetriglotError("REQUEST_INVALID", detail="expected application/json")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > (limit or MAX_BODY):
            raise MetriglotError("REQUEST_INVALID", detail="too large")
    return bytes(body)


def _json(data: dict, locale: str | None, status: int = 200) -> Response:
    text = dumps(data, locale)
    return Response(text, status, media_type="application/json", headers=HEADERS)
