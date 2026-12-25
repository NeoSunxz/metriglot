"""MCP server: the tools an AI agent uses."""

from __future__ import annotations

from html import escape

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from .builder import Builder, request_locale
from .compiler import Filter, OrderBy, Query, TimeRange
from .engine import Engine
from .i18n import MetriglotError

INSTRUCTIONS = """\
Answer data questions using only the measures and fields defined in this model.
1. Call search_model with the user's own words, in their language.
   Call describe_model for the full list.
2. Call query with the ids you found. Do not guess ids.
3. If no measure fits, say that it is not defined. Do not invent a calculation.
Never add up or average ratio measures across rows: query again at the level you need.
If truncated is true, tell the user the result is incomplete.
Pass the user's language as locale, for example en, zh-CN, ja.
"""


def build_server(engine: Engine) -> MCPServer:
    server = MCPServer("metriglot", instructions=INSTRUCTIONS)
    read_only = ToolAnnotations(read_only_hint=True)

    @server.tool(annotations=read_only)
    def describe_model(locale: str | None = None) -> dict:
        """List every measure and field with its meaning, and which fields fit which measure."""
        return engine.model.describe(locale)

    @server.tool(annotations=read_only)
    def search_model(text: str, locale: str | None = None) -> dict:
        """Find measures and fields by name or synonym. Accepts any language in the model."""
        return {"matches": engine.model.search(text, locale)}

    @server.tool(annotations=read_only)
    def query(
        measures: list[str],
        dimensions: list[str] | None = None,
        filters: list[Filter] | None = None,
        time: TimeRange | None = None,
        order_by: list[OrderBy] | None = None,
        limit: int = 1000,
        locale: str | None = None,
    ) -> dict:
        """Query measures, optionally grouped by dimensions and by time grain.

        Dates in `time` are inclusive and use the model's time zone. Sort by a measure id, a
        dimension id, or `time`. Filter values must match the stored data exactly.
        """
        try:
            request = Query(
                measures=measures,
                dimensions=dimensions or [],
                filters=filters or [],
                time=time,
                order_by=order_by or [],
                limit=limit,
            )
            return engine.query(request, locale)
        except MetriglotError as e:
            return {"error": e.to_dict(locale)}

    return server


def http_options(public_host: str | None) -> dict:
    """Stateless, so the server can restart or sleep without breaking clients."""
    options: dict = {"stateless_http": True, "json_response": True, "host": "127.0.0.1"}
    if public_host:
        options["host"] = "0.0.0.0"
        options["transport_security"] = TransportSecuritySettings(
            allowed_hosts=[public_host], allowed_origins=[f"https://{public_host}"]
        )
    return options


def build_http_server(
    engine: Engine, public_host: str | None = None, builder: Builder | None = None
) -> MCPServer:
    server = build_server(engine)

    @server.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> Response:
        # Does not touch the database, so health checks do not keep a serverless one awake.
        return JSONResponse({"status": "ok"})

    if builder:
        builder.add_routes(server)
        return server

    @server.custom_route("/", methods=["GET"])
    async def home(request: Request) -> Response:
        locale = request.query_params.get("lang") or request_locale(request)
        base = f"https://{public_host}" if public_host else str(request.base_url).rstrip("/")
        return HTMLResponse(_home(engine.model.describe(locale), f"{base}/mcp"))

    return server


def run_http(
    engine: Engine, port: int, public_host: str | None, builder: Builder | None = None
) -> None:
    options = http_options(public_host)
    build_http_server(engine, public_host, builder).run("streamable-http", port=port, **options)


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
