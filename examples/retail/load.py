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

from metriglot.model import load
from metriglot.store import Store

HERE = Path(__file__).parent
FIRST = "2025-01-01"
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


def add_reports(dsn: str) -> None:
    model = load(HERE / "model.yaml")
    store = Store(dsn, model.id, model.to_data())
    for report in yaml.safe_load((HERE / "reports.yaml").read_text(encoding="utf-8")):
        store.run(
            "INSERT INTO metriglot.reports (model_id, owner, author, title, shared, items)"
            " VALUES (%s, 'admin', 'admin', %s, true, %s)",
            [model.id, report["title"], Jsonb(report["items"])],
        )


def main() -> None:
    dsn = os.environ["METRIGLOT_STORE_DSN"]
    logins = [os.environ["METRIGLOT_DSN"], *os.environ.get("METRIGLOT_COMPARE_DSNS", "").split()]
    print("Loading the demo data. The first time takes up to a minute.", flush=True)
    with psycopg.connect(dsn, autocommit=True) as conn:
        new = fill(conn, dsns=logins)
    if new:
        add_reports(dsn)
    if len(sys.argv) > 1:
        from metriglot.cli import main as run

        sys.exit(run(sys.argv[1:]))


if __name__ == "__main__":
    main()
