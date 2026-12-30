"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from . import __version__, postgres
from .compiler import Query, compile_query
from .engine import Engine
from .i18n import MetriglotError
from .model import from_data, load


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="metriglot", description="Semantic layer for AI agents.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--locale", help="language for labels and messages, e.g. en or zh-CN")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, text: str, model: bool = True) -> argparse.ArgumentParser:
        p = commands.add_parser(name, help=text, description=text)
        if model:
            p.add_argument("model", type=Path, nargs="?" if name == "serve" else None)
        return p

    add("draft", "Propose a model from a database schema.", model=False).add_argument("schema")
    add("validate", "Check a model file without a database.")
    add("check", "Check a model against the database.")
    add("describe", "Show what an AI agent sees.")
    for name, text in (("compile", "Show the SQL for a query."), ("query", "Run a query.")):
        add(name, text).add_argument("json", help='e.g. \'{"measures": ["revenue"]}\'')
    serve = add("serve", "Run the MCP server, over stdio unless --http is given.")
    serve.add_argument(
        "--schema",
        help="start without a model file: the first version is proposed from this database "
        "schema, then edited in the browser",
    )
    serve.add_argument("--http", action="store_true", help="serve over HTTP at /mcp")
    serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    serve.add_argument(
        "--listen",
        metavar="ADDRESS",
        help="network address to listen on instead of 127.0.0.1. In a container use 0.0.0.0 and "
        "limit access where the port is published",
    )
    serve.add_argument(
        "--allow-host",
        metavar="HOSTNAME",
        help="name or address, besides localhost, that AI agents in the local network use to "
        "connect over http",
    )
    serve.add_argument(
        "--public-host",
        metavar="HOSTNAME",
        default=os.environ.get("RENDER_EXTERNAL_HOSTNAME"),  # set by the host of the free demo
        help="accept connections from other machines for this host name. With an administrator "
        "password, AI agents need an access key. Otherwise anyone who can reach the server can "
        "query everything its database login can see",
    )
    serve.add_argument(
        "--demo",
        action="store_true",
        help="let anyone open the model builder and try changes, which stay in their browser",
    )
    args = parser.parse_args(argv)

    def show(data: object) -> None:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))

    def dsn() -> str:
        if value := os.environ.get("METRIGLOT_DSN"):
            return value
        parser.error("set METRIGLOT_DSN to a PostgreSQL connection string")

    try:
        if args.command == "draft":
            model, warnings = postgres.draft(dsn(), args.schema, postgres.Limits())
            for w in warnings:
                print(f"warning: {w}", file=sys.stderr)
            print(yaml.safe_dump(model, allow_unicode=True, sort_keys=False), end="")
            return 0

        if args.command == "serve" and bool(args.model) == bool(args.schema):
            parser.error("serve needs either a model file or --schema")
        if args.command == "serve" and args.schema:
            if not (args.http and os.environ.get("METRIGLOT_ADMIN_PASSWORD")):
                parser.error("--schema needs --http and METRIGLOT_ADMIN_PASSWORD")
            data, warnings = postgres.draft(dsn(), args.schema, postgres.Limits())
            for w in warnings:
                print(f"warning: {w}", file=sys.stderr)
            model = from_data(data)
        else:
            model = load(args.model)
        if args.command == "validate":
            print("ok")
        elif args.command == "check":
            postgres.check_live(dsn(), model, postgres.Limits())
            print("ok")
        elif args.command == "describe":
            show(model.describe(args.locale))
        elif args.command == "compile":
            c = compile_query(model, Query.model_validate_json(args.json), args.locale)
            show({"sql": c.sql, "params": c.params})
        else:
            audit = os.environ.get("METRIGLOT_AUDIT_LOG")
            engine = Engine(model, dsn(), audit_path=Path(audit) if audit else None)
            if args.command == "query":
                show(engine.query(Query.model_validate_json(args.json), args.locale))
            else:
                from .server import build_server, run_http

                if args.public_host and not args.http:
                    parser.error("--public-host needs --http")
                if args.listen and not args.http:
                    parser.error("--listen needs --http")
                if args.allow_host and (args.public_host or not args.http):
                    parser.error("--allow-host needs --http and cannot be used with --public-host")
                if args.demo and not args.http:
                    parser.error("--demo needs --http")
                if args.http:
                    builder = _builder(parser, args, engine)
                    hosts = args.listen, args.allow_host
                    run_http(engine, args.port, args.public_host, builder, *hosts)
                else:
                    build_server(engine).run()
    except KeyboardInterrupt:
        return 130
    except MetriglotError as e:
        print(f"{e.code}: {e.message(args.locale)}", file=sys.stderr)
        return 1
    except (ValidationError, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


def _builder(parser: argparse.ArgumentParser, args: argparse.Namespace, engine: Engine):
    """The web model builder, when a password or --demo turns it on."""
    from .assistant import Assistant
    from .builder import Builder, load_checks
    from .store import Store

    password = os.environ.get("METRIGLOT_ADMIN_PASSWORD")
    store_dsn = os.environ.get("METRIGLOT_STORE_DSN")
    if not (password or args.demo):
        return None
    if password and len(password) < 12:
        parser.error("METRIGLOT_ADMIN_PASSWORD needs at least 12 characters")
    if not store_dsn:
        parser.error("set METRIGLOT_STORE_DSN: a database for accounts and conversations")
    model = engine.model
    store = Store(store_dsn, model.id, model.to_data())
    if args.model and store.get() != model.to_data():
        note = "Using the version published on the Model page. The file is different."
        print(note, file=sys.stderr)
    return Builder(
        engine,
        store=store,
        password=password,
        demo=args.demo,
        checks=load_checks(args.model) if args.model else [],
        compare_dsns=os.environ.get("METRIGLOT_COMPARE_DSNS", "").split(),
        secure_cookie=bool(args.public_host),
        assistant=Assistant.from_environment(),
        daily_questions=int(os.environ.get("METRIGLOT_AI_DAILY_LIMIT", 100)),
    )


if __name__ == "__main__":
    sys.exit(main())
