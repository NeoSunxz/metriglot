"""The data of the example retailer: seed.sql creates it, a function in the database adds days."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import psycopg

SCHEMA = "retail"
LOGINS = ("metriglot_all", "metriglot_cn")
EXAMPLES = 2  # raise it to replace the example dashboards of existing demos
FORMER = ["经营概览", "利润与退款", "Business overview", "Margin and refunds"]


def create(conn: psycopg.Connection) -> None:
    conn.execute((Path(__file__).parent / "seed.sql").read_text(encoding="utf-8"))


def add(conn: psycopg.Connection, last: date) -> None:
    conn.execute(
        "SELECT retail.add_days(d, %(last)s) FROM (SELECT coalesce(max(visited_on) + 1,"
        " '2025-01-01'::date) AS d FROM retail.visits) x WHERE d <= %(last)s",
        {"last": last},
    )
