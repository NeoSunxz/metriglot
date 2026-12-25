"""MCP server: the tools an AI agent uses."""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from html import escape

from anyio import to_thread
from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from .builder import Builder
from .engine import Engine
from .i18n import MetriglotError
from .routes import add_routes, request_locale
from .tools import INSTRUCTIONS, Tools

# Set for each request, because an access key decides which database login is used.
_current: ContextVar[Engine] = ContextVar("engine")


def build_server(engine: Engine | Callable[[], Engine]) -> MCPServer:
    server = MCPServer("metriglot", instructions=INSTRUCTIONS)
    read_only = ToolAnnotations(read_only_hint=True)

    source = engine if callable(engine) else lambda: engine
    for tool in Tools(source).all().values():
        server.add_tool(tool, annotations=read_only)
    return server


def http_options(public_host: str | None, allow_host: str | None = None) -> dict:
    """Stateless, so the server can restart or sleep without breaking clients."""
    options: dict = {"stateless_http": True, "json_response": True, "host": "127.0.0.1"}
    if public_host:
        options["host"] = "0.0.0.0"
        options["transport_security"] = TransportSecuritySettings(
            allowed_hosts=[public_host], allowed_origins=[f"https://{public_host}"]
        )
    elif allow_host:
        hosts = ["localhost", "127.0.0.1", "[::1]", allow_host]
        options["transport_security"] = TransportSecuritySettings(
            allowed_hosts=[f"{h}:*" for h in hosts],
            allowed_origins=[f"http://{h}:*" for h in hosts],
        )
    return options


def build_http_server(
    engine: Engine, public_host: str | None = None, builder: Builder | None = None
) -> MCPServer:
    server = build_server(_current.get if builder else engine)

    @server.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> Response:
        # Does not touch the database, so health checks do not keep a serverless one awake.
        return JSONResponse({"status": "ok"})

    if builder:
        add_routes(server, builder)
        return server

    @server.custom_route("/", methods=["GET"])
    async def home(request: Request) -> Response:
        locale = request.query_params.get("lang") or request_locale(request)
        base = f"https://{public_host}" if public_host else str(request.base_url).rstrip("/")
        return HTMLResponse(_home(engine.model.describe(locale), f"{base}/mcp"))

    return server


def run_http(
    engine: Engine,
    port: int,
    public_host: str | None,
    builder: Builder | None = None,
    listen: str | None = None,
    allow_host: str | None = None,
) -> None:
    import uvicorn

    app = build_app(engine, public_host, builder, allow_host)
    host = listen or http_options(public_host)["host"]
    uvicorn.run(app, host=host, port=port, log_level="warning")


def build_app(
    engine: Engine,
    public_host: str | None = None,
    builder: Builder | None = None,
    allow_host: str | None = None,
):
    server = build_http_server(engine, public_host, builder)
    app = server.streamable_http_app(**http_options(public_host, allow_host))
    return _AgentAccess(app, builder) if builder else app


class _AgentAccess:
    """Checks the access key of AI agents before a request reaches the MCP server."""

    def __init__(self, app, builder: Builder) -> None:
        self.app, self.builder = app, builder

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["path"].rstrip("/") != "/mcp":
            return await self.app(scope, receive, send)
        request = Request(scope)
        kind, _, key = request.headers.get("authorization", "").partition(" ")
        key = key.strip() if kind.lower() == "bearer" else None
        try:
            _current.set(await to_thread.run_sync(self.builder.agent_engine, key))
        except MetriglotError as e:
            refused = e.code in ("KEY_REQUIRED", "KEY_INVALID")
            error = {"error": e.to_dict(request_locale(request))}
            headers = {"WWW-Authenticate": "Bearer"} if refused else {}
            response = JSONResponse(error, 401 if refused else 503, headers)
            return await response(scope, receive, send)
        await self.app(scope, receive, send)


def _home(model: dict, url: str) -> str:
    rows = "".join(
        f"<tr><td>{escape(m['label'])}</td><td><code>{escape(m['id'])}</code></td>"
        f"<td>{escape(m.get('description', ''))}</td></tr>"
        for m in model["measures"]
    )
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{escape(model["label"])} · Metriglot</title>
<style>
body {{ font: 16px/1.6 system-ui, sans-serif }}
body {{ max-width: 46rem; margin: 3rem auto; padding: 0 1rem }}
td {{ padding: .4rem 1rem .4rem 0; border-top: 1px solid #8884; vertical-align: top }}
code {{ overflow-wrap: anywhere }}
</style></head><body>
<h1>{escape(model["label"])}</h1>
<p>MCP: <code>{escape(url)}</code></p>
<table>{rows}</table>
<p><a href="?lang=en">English</a> · <a href="?lang=zh-CN">简体中文</a></p>
</body></html>"""
