"""Load the data of an example, or add the days since the last time. Then run metriglot on it.

    python examples/load.py retail|manufacturer|software|clinics [arguments for metriglot serve]

METRIGLOT_STORE_DSN must be a login that may create schemas and logins. The logins in
METRIGLOT_DSN and METRIGLOT_COMPARE_DSNS are created with the passwords given there.

Each example has a data.py. That of the retailer has its data made in the database. The others
return all rows up to a day, and everything is replaced when there is a new day.
"""

import importlib.util
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import ModuleType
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
EXAMPLES = ("retail", "manufacturer", "software", "clinics")
LOCALES = ("en", "zh-CN")  # the pages list the last one first
sys.path.insert(0, str(HERE))


def example(name: str) -> ModuleType:
    if name not in EXAMPLES:
        sys.exit(f"Unknown example '{name}'. There are: {', '.join(EXAMPLES)}")
    spec = importlib.util.spec_from_file_location(f"{name}_data", HERE / name / "data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fill(conn: psycopg.Connection, data: ModuleType, last=None, dsns=()) -> bool:
    """Bring the data up to yesterday, or to `last`. True if there was none before."""
    last = last or datetime.now(ZoneInfo("Asia/Shanghai")).date() - timedelta(days=1)
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(20250101)")  # two servers may start at once
        new = conn.execute("SELECT to_regnamespace(%s) IS NULL", [data.SCHEMA]).fetchone()[0]
        if new:
            for dsn in dsns:
                _create_login(conn, conninfo_to_dict(dsn), data.LOGINS)
        if hasattr(data, "add"):
            if new:
                data.create(conn)
            data.add(conn, last)
        else:
            conn.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(data.SCHEMA)))
            if new:
                _create(conn, data)
            _replace(conn, data, last)
        conn.execute("ANALYZE")
    return new


def _create(conn: psycopg.Connection, data: ModuleType) -> None:
    schema = sql.Identifier(data.SCHEMA)
    conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
    for file in (Path(data.__file__).parent / "schema.sql", HERE / "staff.sql"):
        conn.execute(file.read_text(encoding="utf-8"))
    for name in data.LOGINS:
        login = sql.Identifier(name)
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name]).fetchone():
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN").format(login))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, login))
        grant = "GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}"
        conn.execute(sql.SQL(grant).format(schema, login))
    # Without a rule for a table, a login sees none of its rows.
    rules = {"metriglot_all": dict.fromkeys(data.FACTS, "true")} | data.RULES
    for table in data.FACTS:
        table = sql.Identifier(table)
        conn.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(table))
    for login, tables in rules.items():
        for table, condition in tables.items():
            rule = "CREATE POLICY {0} ON {1} FOR SELECT TO {0} USING ({2})"
            names = sql.Identifier(login), sql.Identifier(table), sql.SQL(condition)
            conn.execute(sql.SQL(rule).format(*names))


def _replace(conn: psycopg.Connection, data: ModuleType, last: date) -> None:
    if conn.execute("SELECT max(as_of) FROM staff").fetchone()[0] == last:
        return
    tables = data.tables(last)
    names = sql.SQL(", ").join(map(sql.Identifier, tables))
    conn.execute(sql.SQL("TRUNCATE {}").format(names))
    for name, (columns, rows) in tables.items():
        copy = sql.SQL("COPY {} ({}) FROM STDIN").format(sql.Identifier(name), sql.SQL(columns))
        with conn.cursor().copy(copy) as out:
            for row in rows:
                out.write_row(row)


def _create_login(conn: psycopg.Connection, dsn: dict, logins: tuple[str, ...]) -> None:
    name, password = dsn.get("user"), dsn.get("password")
    known = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name]).fetchone()
    if name in logins and password and not known:
        create = sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}")
        conn.execute(create.format(sql.Identifier(name), sql.Literal(password)))


def _folder(data: ModuleType) -> Path:
    return Path(data.__file__).parent


def _in(locale: str, node: object) -> object:
    """Texts are written in both languages next to each other."""
    if isinstance(node, list):
        return [_in(locale, x) for x in node]
    if not isinstance(node, dict):
        return node
    if node.keys() == {"en", "zh-CN"}:
        return node[locale]
    return {k: _in(locale, v) for k, v in node.items()}


def _done(key: str, data: ModuleType) -> str:
    """Settings are for the whole database, which may hold several examples after another."""
    return key if data.SCHEMA == "retail" else f"{key}_{data.SCHEMA}"


def add_dashboards(dsn: str, data: ModuleType) -> None:
    """Once for each version of the examples. Dashboards that somebody changed are kept."""
    model = load(_folder(data) / "model.yaml")
    store = Store(dsn, model.id, model.to_data())
    if store.setting(_done("examples", data)) == data.EXAMPLES:
        return
    store.run(
        "DELETE FROM metriglot.dashboards"
        " WHERE model_id = %s AND owner = 'admin' AND updated_at = created_at AND title = ANY(%s)",
        [model.id, data.FORMER],
    )
    written = yaml.safe_load((_folder(data) / "dashboards.yaml").read_text(encoding="utf-8"))
    # Those of the retailer are written once for each language.
    both = [_in(x, b) for x in LOCALES for b in written if isinstance(b["title"], dict)]
    for board in [b for b in written if isinstance(b["title"], str)] + both:
        store.run(
            "INSERT INTO metriglot.dashboards"
            " (model_id, owner, author, title, shared, items, settings)"
            " VALUES (%s, 'admin', 'admin', %s, true, %s, %s)",
            [model.id, board["title"], Jsonb(board["items"]), Jsonb(board["settings"])],
        )
    store.set_setting(_done("examples", data), data.EXAMPLES)


def add_reports(dsn: str, login: str, data: ModuleType) -> None:
    """A finished report, so that there is one to read without an AI. `login` sees all rows."""
    file = _folder(data) / "reports.yaml"
    if not file.exists():
        return
    model = load(_folder(data) / "model.yaml")
    store = Store(dsn, model.id, model.to_data())
    if store.setting(_done("example_reports", data)):
        return
    engine = Engine(model, login)
    for written in yaml.safe_load(file.read_text(encoding="utf-8")):
        for locale in LOCALES:
            content, results = _report(engine, written, locale)
            store.run(
                "INSERT INTO metriglot.reports"
                " (model_id, owner, author, title, shared, content, results)"
                " VALUES (%s, 'admin', 'admin', %s, true, %s, %s)",
                [model.id, content.pop("title"), Jsonb(content), Jsonb(results)],
            )
    store.set_setting(_done("example_reports", data), 1)


def _report(engine: Engine, written: dict, locale: str) -> tuple[dict, dict]:
    results = {}
    period = {"start": written["start"], "end": written["end"]}

    def figure(entry: dict) -> dict:
        request = Query.model_validate({"time": period} | entry["request"])
        name = f"r{len(results) + 1}"
        results[name] = result(engine, request, entry.get("compare", "none"), locale)
        kept = {k: v for k, v in entry.items() if k not in ("request", "compare")}
        return kept | {"result": name}

    def with_figures(node: object) -> object:
        if isinstance(node, list):
            return [with_figures(x) for x in node]
        if not isinstance(node, dict):
            return node
        return figure(node) if "request" in node else {k: with_figures(v) for k, v in node.items()}

    return Content.model_validate(with_figures(_in(locale, written))).model_dump(
        mode="json"
    ), results


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    name = sys.argv[1]
    data = example(name)
    dsn, login = os.environ["METRIGLOT_STORE_DSN"], os.environ["METRIGLOT_DSN"]
    if "METRIGLOT_COMPARE_DSNS" not in os.environ and not conninfo_to_dict(login).get("password"):
        others = [login.replace(data.LOGINS[0], other) for other in data.LOGINS[1:]]
        os.environ["METRIGLOT_COMPARE_DSNS"] = " ".join(others)
    logins = [login, *os.environ.get("METRIGLOT_COMPARE_DSNS", "").split()]
    print(f"Loading the example '{name}'. The first time takes up to a minute.", flush=True)
    with psycopg.connect(dsn, autocommit=True) as conn:
        fill(conn, data, dsns=logins)
    add_dashboards(dsn, data)
    add_reports(dsn, login, data)
    if len(sys.argv) > 2:
        from metriglot.cli import main as run

        sys.exit(run([sys.argv[2], str(HERE / name / "model.yaml"), *sys.argv[3:]]))


if __name__ == "__main__":
    main()
