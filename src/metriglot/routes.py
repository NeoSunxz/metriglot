"""Serves the web model builder: sign-in, its JSON API and the static page.

Administrators sign in with a password and can save and publish. In demo mode, visitors can
also try changes. Their changes stay in the browser and are limited to the published tables.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from collections.abc import AsyncIterator, Callable
from importlib import resources

from anyio import CapacityLimiter, to_thread
from mcp.server import MCPServer
from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from .builder import AskBody, Builder, dumps, parse_body
from .i18n import MetriglotError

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


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=500)


class LogoutBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sessions:
    def __init__(self, builder: Builder) -> None:
        self.builder = builder
        self._secret = secrets.token_bytes(32)
        self._failures: list[float] = []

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
        if not self.builder.password or not hmac.compare_digest(
            body.password.encode(), self.builder.password.encode()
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
            secure=self.builder.secure_cookie,
        )
        return response

    def logout(self, body: LogoutBody) -> Response:
        response = JSONResponse({"ok": True})
        response.delete_cookie(
            COOKIE, httponly=True, samesite="strict", secure=self.builder.secure_cookie
        )
        return response


def add_routes(server: MCPServer, builder: Builder) -> None:
    sessions = Sessions(builder)
    # Slow queries from visitors must not use up every worker thread.
    limiter = CapacityLimiter(4)
    answering = CapacityLimiter(4)

    def route(path: str, method: str, call: Callable[[bytes, bool], dict | Response]) -> None:
        @server.custom_route(f"/api/{path}", methods=[method])
        async def handler(request: Request) -> Response:
            locale = request_locale(request)
            try:
                admin = sessions.is_admin(request)
                body = await _read(request) if method == "POST" else b""
                data = await to_thread.run_sync(lambda: call(body, admin), limiter=limiter)
                if isinstance(data, Response):
                    return data
                return _json(data, locale)
            except MetriglotError as e:
                status = 401 if e.code in ("SIGN_IN_REQUIRED", "WRONG_PASSWORD") else 400
                return _json({"error": e}, locale, status)

    route("login", "POST", lambda body, _: sessions.login(parse_body(LoginBody, body)))
    route("logout", "POST", lambda body, _: sessions.logout(parse_body(LogoutBody, body)))
    for path, (schema, _, _) in builder.endpoints().items():
        method = "POST" if schema else "GET"
        route(path, method, lambda body, admin, path=path: builder.call(path, body, admin))

    @server.custom_route("/api/ask", methods=["POST"])
    async def ask(request: Request) -> Response:
        """One JSON object per line, sent as the answer is written."""
        locale = request_locale(request)
        try:
            body = parse_body(AskBody, await _read(request))
            admin = sessions.is_admin(request)
            if answering.available_tokens < 1:
                raise MetriglotError("AI_BUSY")
            events = await to_thread.run_sync(builder.ask, body, admin, locale, limiter=limiter)
        except MetriglotError as e:
            status = 401 if e.code == "SIGN_IN_REQUIRED" else 400
            return _json({"error": e}, locale, status)

        async def lines() -> AsyncIterator[str]:
            async with answering:
                while event := await to_thread.run_sync(next, events, None):
                    yield dumps(event, locale) + "\n"

        headers = HEADERS | {"X-Accel-Buffering": "no"}
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers=headers)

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


async def _read(request: Request) -> bytes:
    # A JSON content type cannot be sent by another site's form.
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise MetriglotError("REQUEST_INVALID", detail="expected application/json")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise MetriglotError("REQUEST_INVALID", detail="too large")
    return bytes(body)


def _json(data: dict, locale: str | None, status: int = 200) -> Response:
    text = dumps(data, locale)
    return Response(text, status, media_type="application/json", headers=HEADERS)
