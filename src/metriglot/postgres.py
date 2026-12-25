"""PostgreSQL: safe execution, live checks and drafting a model from an existing schema."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import psycopg
from psycopg import sql as pg

from .compiler import Compiled
from .i18n import MetriglotError
from .model import Model

NUMERIC = {"smallint", "integer", "bigint", "numeric", "real", "double precision"}
TYPES = {
    "smallint": "integer",
    "integer": "integer",
    "bigint": "integer",
    "numeric": "number",
    "real": "number",
    "double precision": "number",
    "boolean": "boolean",
    "date": "date",
    "timestamp without time zone": "timestamp",
    "timestamp with time zone": "timestamptz",
    "text": "string",
    "character varying": "string",
    "character": "string",
    "uuid": "string",
    "USER-DEFINED": "string",
}


@dataclass
class Limits:
    timeout_seconds: int = 30
    max_cost: float = 10_000_000


@contextmanager
def session(dsn: str, limits: Limits) -> Iterator[psycopg.Connection]:
    """A read-only transaction with a server-side timeout."""
    try:
        with psycopg.connect(dsn, connect_timeout=10) as conn:
            conn.read_only = True
            timeout = f"{limits.timeout_seconds}s"
            conn.execute("SELECT set_config('statement_timeout', %s, true)", [timeout])
            yield conn
    except psycopg.errors.QueryCanceled as e:
        raise MetriglotError("QUERY_TIMEOUT", seconds=limits.timeout_seconds) from e
    except psycopg.Error as e:
        # Driver messages may contain host names or data, so only the code is exposed.
        raise MetriglotError("DATABASE_ERROR", sqlstate=e.sqlstate or "connection") from e


def execute(dsn: str, compiled: Compiled, model: Model, limits: Limits) -> tuple[list[dict], bool]:
    """Run a compiled query. Returns the rows and whether the result was truncated."""
    with session(dsn, limits) as conn:
        verify_access(conn, model)
        plan = conn.execute("EXPLAIN (FORMAT JSON) " + compiled.sql, compiled.params).fetchone()[0]
        cost = plan[0]["Plan"]["Total Cost"]
        if cost > limits.max_cost:
            raise MetriglotError("QUERY_TOO_EXPENSIVE", cost=round(cost), limit=limits.max_cost)
        rows = conn.execute(compiled.sql, compiled.params).fetchmany(compiled.limit + 1)
    names = [c["name"] for c in compiled.columns]
    data = [dict(zip(names, map(_json, row), strict=True)) for row in rows[: compiled.limit]]
    return data, len(rows) > compiled.limit


def verify_access(conn: psycopg.Connection, model: Model) -> None:
    """Refuse to run when the model expects row-level security but the login can avoid it.

    Only tables that measures aggregate need a policy: lookup tables are never queried alone,
    so their values are visible only through fact rows the login may already see.
    """
    if model.row_security == "open":
        return
    login, bypass = conn.execute(
        "SELECT rolname, rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
    ).fetchone()
    if bypass:
        raise MetriglotError("UNSAFE_LOGIN", login=login)
    for table_id in {m.table for m in model.measures if m.table}:
        t = model.get_table(table_id)
        row = conn.execute(
            "SELECT c.relkind = ANY ('{r,p}'), c.relrowsecurity,"
            " pg_has_role(current_user, c.relowner, 'MEMBER')"
            " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = %s AND c.relname = %s",
            [t.db_schema, t.table],
        ).fetchone()
        name = f"{t.db_schema}.{t.table}"
        if row is None:
            raise MetriglotError("RELATION_NOT_FOUND", table=name)
        is_table, secured, owner = row
        # Views are refused because the tables behind them would need the same checks.
        if not (is_table and secured):
            raise MetriglotError("ROW_SECURITY_MISSING", table=name)
        if owner:
            raise MetriglotError("UNSAFE_LOGIN", login=login)


def check_live(dsn: str, model: Model, limits: Limits) -> None:
    """Check a model against the database: access, columns, and that join keys are unique."""
    with session(dsn, limits) as conn:
        verify_access(conn, model)
        for t in model.tables:
            columns = {*t.primary_key, *(d.column for d in t.dimensions)}
            columns |= {m.column for m in model.measures if m.table == t.id and m.column}
            columns |= {r.column for r in model.relationships if r.table == t.id}
            table = pg.Identifier(t.db_schema, t.table)
            listed = pg.SQL(", ").join(map(pg.Identifier, sorted(columns)))
            try:
                conn.execute(pg.SQL("SELECT {} FROM {} LIMIT 0").format(listed, table))
            except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege) as e:
                name = f"{t.db_schema}.{t.table}"
                raise MetriglotError("RELATION_NOT_FOUND", table=name) from e
            if any(r.to == t.id for r in model.relationships):
                key = pg.Identifier(t.primary_key[0])
                query = pg.SQL("SELECT 1 FROM {} GROUP BY {} HAVING COUNT(*) > 1 LIMIT 1")
                if conn.execute(query.format(table, key)).fetchone():
                    raise MetriglotError("KEY_NOT_UNIQUE", table=t.id)


def _read_schema(conn: psycopg.Connection, schema: str) -> tuple[list[tuple], list[tuple]]:
    """Columns the login can read, and the primary and foreign keys."""
    columns = conn.execute(
        "SELECT c.table_name, c.column_name, c.data_type FROM information_schema.columns c"
        " JOIN information_schema.tables t USING (table_schema, table_name)"
        " WHERE c.table_schema = %s AND t.table_type = 'BASE TABLE'"
        " ORDER BY c.table_name, c.ordinal_position",
        [schema],
    ).fetchall()
    # pg_constraint is readable without owning the tables, unlike information_schema.
    keys = conn.execute(
        "SELECT c.relname, k.contype::text, f.relname, fn.nspname,"
        " ARRAY(SELECT a.attname::text FROM unnest(k.conkey) WITH ORDINALITY u(n, i)"
        "   JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = u.n ORDER BY i),"
        " ARRAY(SELECT a.attname::text FROM unnest(k.confkey) WITH ORDINALITY u(n, i)"
        "   JOIN pg_attribute a ON a.attrelid = k.confrelid AND a.attnum = u.n ORDER BY i)"
        " FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " LEFT JOIN pg_class f ON f.oid = k.confrelid"
        " LEFT JOIN pg_namespace fn ON fn.oid = f.relnamespace"
        " WHERE n.nspname = %s AND k.contype IN ('p', 'f') ORDER BY k.conname",
        [schema],
    ).fetchall()
    return columns, keys


def catalog(dsn: str, schemas: list[str], limits: Limits) -> list[dict]:
    """Tables and columns that can be added to a model, with suggested ids."""
    out = []
    with session(dsn, limits) as conn:
        for schema in schemas:
            columns, keys = _read_schema(conn, schema)
            primary = {row[0]: row[4] for row in keys if row[1] == "p"}
            foreign = [r for r in keys if r[1] == "f" and len(r[4]) == 1 and r[3] == schema]
            taken: set[str] = set()
            for name in dict.fromkeys(row[0] for row in columns):
                ids: set[str] = set()
                own = [r for r in foreign if r[0] == name]
                links = [{"column": r[4][0], "table": r[2], "to_column": r[5][0]} for r in own]
                fields = [
                    {
                        "column": column,
                        "id": _slug(column, "field", ids),
                        "type": TYPES.get(data_type),
                        "primary": column in primary.get(name, []),
                        "foreign": any(link["column"] == column for link in links),
                    }
                    for table, column, data_type in columns
                    if table == name
                ]
                table = {"schema": schema, "table": name, "id": _slug(name, "table", taken)}
                table |= {"title": _title(name), "primary_key": primary.get(name, [])}
                out.append(table | {"columns": fields, "links": links})
    return out


def check_relationships(dsn: str, model: Model, limits: Limits) -> list[str]:
    """Check each relationship against the data: 'ok', 'key_not_unique' or 'unmatched'."""
    out = []
    with session(dsn, limits) as conn:
        verify_access(conn, model)
        for r in model.relationships:
            source, target = model.get_table(r.table), model.get_table(r.to)
            names = {
                "source": pg.Identifier(source.db_schema, source.table),
                "target": pg.Identifier(target.db_schema, target.table),
                "column": pg.Identifier(r.column),
                "key": pg.Identifier(r.to_column),
            }
            duplicate = "SELECT 1 FROM {target} GROUP BY {key} HAVING COUNT(*) > 1 LIMIT 1"
            orphan = (
                "SELECT 1 FROM {source} s WHERE s.{column} IS NOT NULL AND NOT EXISTS"
                " (SELECT 1 FROM {target} t WHERE t.{key} = s.{column}) LIMIT 1"
            )
            if conn.execute(pg.SQL(duplicate).format(**names)).fetchone():
                out.append("key_not_unique")
            elif conn.execute(pg.SQL(orphan).format(**names)).fetchone():
                out.append("unmatched")
            else:
                out.append("ok")
    return out


def field_values(dsn: str, model: Model, ref: str, limits: Limits, count: int = 30) -> list:
    """Stored values of a field, so that filters can be picked instead of typed."""
    table, dim = model.get_field(ref)
    with session(dsn, limits) as conn:
        verify_access(conn, model)
        query = pg.SQL("SELECT DISTINCT {c} FROM {t} WHERE {c} IS NOT NULL ORDER BY 1 LIMIT %s")
        names = {"c": pg.Identifier(dim.column), "t": pg.Identifier(table.db_schema, table.table)}
        return [_json(row[0]) for row in conn.execute(query.format(**names), [count])]


def login_name(dsn: str, limits: Limits) -> str:
    with session(dsn, limits) as conn:
        return conn.execute("SELECT current_user").fetchone()[0]


def draft(dsn: str, schema: str, limits: Limits) -> tuple[dict, list[str]]:
    """Propose a model from a schema. A person must review it before use."""
    with session(dsn, limits) as conn:
        columns, keys = _read_schema(conn, schema)

    warnings: list[str] = []
    primary = {row[0]: row[4] for row in keys if row[1] == "p"}
    foreign = [row for row in keys if row[1] == "f"]
    foreign_columns = {(row[0], c) for row in foreign for c in row[4]}
    tables: dict[str, dict] = {}
    measures: list[dict] = []
    table_ids: set[str] = set()
    measure_ids: set[str] = set()

    for name in dict.fromkeys(row[0] for row in columns):
        if name not in primary:
            warnings.append(f"skipped table '{name}': no primary key")
            continue
        tid = _slug(name, "table", table_ids)
        table = {"id": tid, "schema": schema, "table": name, "label": {"en": _title(name)}}
        table |= {"primary_key": primary[name], "dimensions": []}
        ids: set[str] = set()
        count_id = _slug(f"{tid}_count", "measure", measure_ids)
        measures.append(
            {"id": count_id, "label": {"en": f"{_title(name)} count"}}
            | {"table": tid, "agg": "count", "format": "integer"}
        )
        for _, column, data_type in (row for row in columns if row[0] == name):
            is_key = column in primary[name] or (name, column) in foreign_columns
            if data_type not in TYPES:
                warnings.append(f"skipped column '{name}.{column}': unsupported type {data_type}")
            elif data_type in NUMERIC and not is_key:
                mid = _slug(f"total_{column}", f"{tid}_total", measure_ids)
                text = f"Total {_title(column).lower()}"
                if "total" in column.lower():
                    text = f"{_title(name)}: {_title(column).lower()}"
                measures.append(
                    {"id": mid, "label": {"en": text}}
                    | {"table": tid, "agg": "sum", "column": column}
                )
            elif not is_key:
                fid = _slug(column, "field", ids)
                field = {"id": fid, "column": column, "type": TYPES[data_type]}
                table["dimensions"].append(field | {"label": {"en": _title(column)}})
                if TYPES[data_type] in ("date", "timestamp", "timestamptz"):
                    table.setdefault("time_field", fid)
        tables[name] = table

    if not tables:
        raise MetriglotError("RELATION_NOT_FOUND", table=schema)
    result = {"version": 1, "id": _slug(schema, "model", set()), "default_locale": "en"}
    result |= {"timezone": "UTC", "row_security": "enforced"}
    result |= {"tables": list(tables.values()), "relationships": [], "measures": measures}
    for source, _, target, target_schema, cols, target_cols in foreign:
        text = f"'{source}' -> '{target}'"
        if source not in tables or target not in tables or target_schema != schema:
            warnings.append(f"skipped relationship {text}: table not in the draft")
            continue
        if len(cols) != 1 or target_cols != primary[target]:
            warnings.append(f"skipped relationship {text}: needs a single-column primary key")
            continue
        relation = {"table": tables[source]["id"], "column": cols[0]}
        relation |= {"to": tables[target]["id"], "to_column": target_cols[0]}
        try:
            candidate = [*result["relationships"], relation]
            Model.model_validate(result | {"relationships": candidate}).check()
        except MetriglotError as e:
            warnings.append(f"skipped relationship {text}: {e}")
            continue
        result["relationships"].append(relation)
    return result, warnings


def _slug(name: str, fallback: str, taken: set[str]) -> str:
    """An ASCII id. Names in other scripts get a numbered id and keep their label."""
    text = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] if name.isascii() else ""
    if not re.match(r"[a-z]", text):
        text = f"{fallback}_{text}".strip("_")
    out, n = text, 2
    while out in taken:
        out, n = f"{text}_{n}", n + 1
    taken.add(out)
    return out


def _title(name: str) -> str:
    text = name.replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def _json(value: object) -> object:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value if value is None or isinstance(value, bool | int | float) else str(value)
