"""Load the demo data, or add the days since the last time. Then run metriglot, if asked to.

    python examples/retail/load.py [arguments for metriglot]

METRIGLOT_STORE_DSN must be a login that may create schemas and logins. The logins in
METRIGLOT_DSN and METRIGLOT_COMPARE_DSNS are created with the passwords given there.
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
import yaml
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from metriglot.compiler import Query
from metriglot.engine import Engine
from metriglot.model import load
from metriglot.reports import Content, result
from metriglot.store import Store

HERE = Path(__file__).parent
FIRST = "2025-01-01"
EXAMPLES = 2  # raise it to replace the example dashboards of existing demos
FORMER = ["经营概览", "利润与退款", "Business overview", "Margin and refunds"]
LOGINS = ("metriglot_all", "metriglot_cn")


def fill(conn: psycopg.Connection, last=None, dsns=()) -> bool:
    """Bring the data up to yesterday, or to `last`. True if there was none before."""
    last = last or datetime.now(ZoneInfo("Asia/Shanghai")).date() - timedelta(days=1)
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(20250101)")  # two servers may start at once
        new = conn.execute("SELECT to_regclass('retail.sales') IS NULL").fetchone()[0]
        if new:
            for dsn in dsns:
                _create_login(conn, conninfo_to_dict(dsn))
            conn.execute((HERE / "seed.sql").read_text(encoding="utf-8"))
        conn.execute(
            "SELECT retail.add_days(d, %(last)s) FROM (SELECT coalesce(max(visited_on) + 1,"
            " %(first)s::date) AS d FROM retail.visits) x WHERE d <= %(last)s",
            {"first": FIRST, "last": last},
        )
        conn.execute("ANALYZE")
    return new


def _create_login(conn: psycopg.Connection, dsn: dict) -> None:
    name, password = dsn.get("user"), dsn.get("password")
    known = conn.execute("SELECT FROM pg_roles WHERE rolname = %s", [name]).fetchone()
    if name in LOGINS and password and not known:
        create = sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}")
        conn.execute(create.format(sql.Identifier(name), sql.Literal(password)))


def add_dashboards(dsn: str) -> None:
    """Once for each version of the examples. Dashboards that somebody changed are kept."""
    model = load(HERE / "model.yaml")
    store = Store(dsn, model.id, model.to_data())
    if store.setting("examples") == EXAMPLES:
        return
    store.run(
        "DELETE FROM metriglot.dashboards"
        " WHERE model_id = %s AND owner = 'admin' AND updated_at = created_at AND title = ANY(%s)",
        [model.id, FORMER],
    )
    for board in yaml.safe_load((HERE / "dashboards.yaml").read_text(encoding="utf-8")):
        store.run(
            "INSERT INTO metriglot.dashboards"
            " (model_id, owner, author, title, shared, items, settings)"
            " VALUES (%s, 'admin', 'admin', %s, true, %s, %s)",
            [model.id, board["title"], Jsonb(board["items"]), Jsonb(board["settings"])],
        )
    store.set_setting("examples", EXAMPLES)


def add_reports(dsn: str, login: str) -> None:
    """A finished report, so that there is one to read without an AI. `login` sees all rows."""
    model = load(HERE / "model.yaml")
    store = Store(dsn, model.id, model.to_data())
    if store.setting("example_reports"):
        return
    engine = Engine(model, login)
    for written in yaml.safe_load((HERE / "reports.yaml").read_text(encoding="utf-8")):
        for locale in ("en", "zh-CN"):  # the page lists the last one first
            content, results = _report(engine, written, locale)
            store.run(
                "INSERT INTO metriglot.reports"
                " (model_id, owner, author, title, shared, content, results)"
                " VALUES (%s, 'admin', 'admin', %s, true, %s, %s)",
                [model.id, content.pop("title"), Jsonb(content), Jsonb(results)],
            )
    store.set_setting("example_reports", 1)


def _report(engine: Engine, written: dict, locale: str) -> tuple[dict, dict]:
    results = {}
    period = {"start": written["start"], "end": written["end"]}

    def figure(entry: dict) -> dict:
        request = Query.model_validate({"time": period} | entry["request"])
        name = f"r{len(results) + 1}"
        results[name] = result(engine, request, entry.get("compare", "none"), locale)
        kept = {k: v for k, v in entry.items() if k not in ("request", "compare")}
        return kept | {"result": name}

    def translated(node: object) -> object:
        if isinstance(node, list):
            return [translated(x) for x in node]
        if not isinstance(node, dict):
            return node
        if node.keys() == {"en", "zh-CN"}:
            return node[locale]
        if "request" in node:
            node = figure(node)
        return {k: translated(v) for k, v in node.items()}

    return Content.model_validate(translated(written)).model_dump(mode="json"), results


def main() -> None:
    dsn = os.environ["METRIGLOT_STORE_DSN"]
    logins = [os.environ["METRIGLOT_DSN"], *os.environ.get("METRIGLOT_COMPARE_DSNS", "").split()]
    print("Loading the demo data. The first time takes up to a minute.", flush=True)
    with psycopg.connect(dsn, autocommit=True) as conn:
        fill(conn, dsns=logins)
    add_dashboards(dsn)
    add_reports(dsn, logins[0])
    if len(sys.argv) > 1:
        from metriglot.cli import main as run

        sys.exit(run(sys.argv[1:]))


if __name__ == "__main__":
    main()
