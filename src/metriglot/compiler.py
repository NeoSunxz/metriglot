"""Compile a structured request into one parameterized SELECT.

The AI chooses measures, fields and filter values. It never supplies SQL: every identifier
comes from the model and every value becomes a bound parameter.

Each fact table is aggregated on its own before results are combined, so joining several fact
tables cannot multiply rows and inflate totals.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

import sqlglot
from pydantic import BaseModel, ConfigDict, Field
from sqlglot import exp

from . import formula
from .i18n import MetriglotError, pick
from .model import Dimension, FieldRef, Filter, Id, Measure, Model, Table

TIME = "time"


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TimeRange(_Request):
    """Applied to the time field of each measure's own table. Both dates are inclusive."""

    start: date | None = None
    end: date | None = None
    grain: Literal["day", "week", "month", "quarter", "year"] | None = None


class OrderBy(_Request):
    field: str
    desc: bool = True


class Query(_Request):
    measures: list[Id] = Field(min_length=1, max_length=20)
    dimensions: list[FieldRef] = Field(default=[], max_length=10)
    filters: list[Filter] = Field(default=[], max_length=20)
    time: TimeRange | None = None
    order_by: list[OrderBy] = Field(default=[], max_length=5)
    limit: int = Field(default=1000, ge=1, le=10000)


@dataclass
class Compiled:
    sql: str
    params: dict[str, object]
    columns: list[dict]
    limit: int
    tables: set[tuple[str, str]] = field(default_factory=set)


def compile_query(
    model: Model, query: Query, locale: str | None = None, dialect: str = "postgres"
) -> Compiled:
    return _Compiler(model, query, locale, dialect).run()


class _Compiler:
    def __init__(self, model: Model, query: Query, locale: str | None, dialect: str) -> None:
        self.model, self.locale, self.dialect = model, locale, dialect
        dedup = {"measures": _dedup(query.measures), "dimensions": _dedup(query.dimensions)}
        self.query = query.model_copy(update=dedup)
        self.params: dict[str, object] = {}
        self.tables: set[tuple[str, str]] = set()

    def run(self) -> Compiled:
        q = self.query
        if q.time and q.time.start and q.time.end and q.time.start > q.time.end:
            raise MetriglotError("INVALID_TIME_RANGE")
        base = {b.id: b for m in q.measures for b in self.model.base_measures(m)}
        for ref in q.dimensions:
            if self.model.get_field(ref)[1].type in ("timestamp", "timestamptz"):
                raise MetriglotError("TIMESTAMP_NOT_GROUPABLE", field=ref)

        facts: dict[str, list[Measure]] = {}
        for b in base.values():
            facts.setdefault(b.table, []).append(b)

        keys = ([TIME] if q.time and q.time.grain else []) + q.dimensions
        parts = [self._fact(t, ms, list(base), keys) for t, ms in facts.items()]
        union = parts[0]
        for part in parts[1:]:
            union = exp.union(union, part, distinct=False)

        sql = self._outer(union, base, keys)
        text = sql.sql(self.dialect)
        _guard(text, self.tables, self.dialect)
        return Compiled(text, self.params, self._columns(keys), q.limit, self.tables)

    # --- one fact table --------------------------------------------------------------------

    def _fact(self, table_id: str, measures: list[Measure], all_ids: list[str], keys: list[str]):
        q, fact = self.query, self.model.get_table(table_id)
        joins: dict[str, exp.Expression] = {}

        def col(ref: str, measure: Measure) -> tuple[exp.Expression, Dimension]:
            table, dim = self.model.get_field(ref)
            path = self.model.path(table_id, table.id)
            if path is None:
                raise MetriglotError("FIELD_NOT_REACHABLE", field=ref, measure=measure.id)
            for r in path:
                on = _column(r.table, r.column).eq(_column(r.to, r.to_column))
                joins.setdefault(r.to, on)
            return _column(table.id, dim.column), dim

        def condition(f: Filter, measure: Measure) -> exp.Expression:
            return self._condition(f, *col(f.field, measure))

        where = [condition(f, measures[0]) for f in q.filters]
        selected: list[exp.Expression] = []
        if q.time:
            selected_time = self._time(fact, measures[0], where)
            if q.time.grain:
                selected.append(selected_time)
        selected += [col(ref, measures[0])[0] for ref in q.dimensions]
        aliased = [e.copy().as_(k, quoted=True) for e, k in zip(selected, keys, strict=True)]

        by_id = {m.id: m for m in measures}
        for mid in all_ids:
            if m := by_id.get(mid):
                self._check_currency(m)
                conditions = [condition(f, m) for f in m.where]
                if m.balance:
                    conditions.append(self._latest(fact, m))
                value = self._aggregate(m, conditions)
            else:
                value = exp.cast(exp.null(), "decimal")
            aliased.append(value.as_(mid, quoted=True))

        select = exp.select(*aliased).from_(self._table(fact))
        for target, on in joins.items():
            select = select.join(self._table(self.model.get_table(target)), on=on, join_type="left")
        if where:
            select = select.where(*where)
        return select.group_by(*selected) if selected else select

    def _table(self, t: Table) -> exp.Expression:
        self.tables.add((t.db_schema, t.table))
        return exp.alias_(exp.table_(t.table, db=t.db_schema, quoted=True), t.id, quoted=True)

    def _aggregate(self, m: Measure, conditions: list[exp.Expression]) -> exp.Expression:
        value = _column(m.table, m.column) if m.column else exp.Literal.number(1)
        if conditions:
            value = exp.case().when(exp.and_(*conditions), value)
        if m.agg == "count_distinct":
            value = exp.Distinct(expressions=[value])
        if m.balance and m.agg.startswith("count"):
            # Nothing was recorded, which does not mean that there were none.
            return exp.func("NULLIF", exp.Count(this=value), exp.Literal.number(0))
        node = {"sum": exp.Sum, "avg": exp.Avg, "min": exp.Min, "max": exp.Max}
        return node.get(m.agg, exp.Count)(this=value)

    def _latest(self, t: Table, m: Measure) -> exp.Expression:
        """Only the last date with rows, in each month or whatever the time is grouped by. It is
        the same date for all groups: one without rows on it has nothing left."""
        column = _column(t.id, self.model.get_field(f"{t.id}.{t.time_field}")[1].column)
        where: list[exp.Expression] = []
        period = self._time(t, m, where) if self.query.time else None
        last = exp.select(exp.Max(this=column.copy())).from_(self._table(t)).where(*where)
        return exp.In(this=column, query=(last.group_by(period) if period else last).subquery())

    def _check_currency(self, m: Measure) -> None:
        ref = m.currency_field
        if not ref or ref in self.query.dimensions:
            return
        for f in (*self.query.filters, *m.where):
            if f.field == ref and f.op == "in" and len(set(f.values)) == 1:
                return
        raise MetriglotError("MIXED_CURRENCY", measure=m.id, field=ref)

    # --- time --------------------------------------------------------------------------------

    def _time(self, t: Table, m: Measure, where: list[exp.Expression]) -> exp.Expression | None:
        """Add range conditions and return the truncated date in the model's time zone."""
        q = self.query.time
        if not t.time_field:
            raise MetriglotError("NO_TIME_FIELD", measure=m.id, table=t.id)
        _, dim = self.model.get_field(f"{t.id}.{t.time_field}")
        column = _column(t.id, dim.column)
        zone = exp.Literal.string(self.model.timezone)

        def bound(day: date) -> exp.Expression:
            if dim.type == "date":
                return exp.cast(self._param(day), "date")
            local = exp.cast(self._param(day), "timestamp")
            if dim.type == "timestamptz":
                return exp.AtTimeZone(this=local, zone=zone.copy())
            return local

        if q.start:
            where.append(exp.GTE(this=column.copy(), expression=bound(q.start)))
        if q.end:
            next_day = bound(q.end + timedelta(days=1))
            where.append(exp.LT(this=column.copy(), expression=next_day))
        if not q.grain:
            return None

        local = exp.cast(column, "timestamp")
        if dim.type == "timestamptz":
            local = exp.AtTimeZone(this=column, zone=zone)
        shift = q.grain == "week" and self.model.week_start == "sunday"
        one_day = exp.Interval(this=exp.Literal.string("1"), unit=exp.var("DAY"))
        if shift:
            local = exp.paren(exp.Add(this=local, expression=one_day.copy()))
        out = exp.TimestampTrunc(this=local, unit=exp.var(q.grain.upper()))
        if shift:
            out = exp.Sub(this=out, expression=one_day)
        return exp.cast(out, "date")

    # --- filters -----------------------------------------------------------------------------

    def _param(self, value: object) -> exp.Expression:
        name = f"p{len(self.params)}"
        self.params[name] = value
        return exp.Placeholder(this=name)

    def _condition(self, f: Filter, column: exp.Expression, dim: Dimension) -> exp.Expression:
        def bad() -> MetriglotError:
            return MetriglotError("INVALID_FILTER", field=f.field, op=f.op)

        if f.op in ("is_null", "not_null"):
            if f.values:
                raise bad()
            test = exp.Is(this=column, expression=exp.null())
            return exp.not_(test) if f.op == "not_null" else test
        if not f.values or (f.op not in ("in", "not_in") and len(f.values) != 1):
            raise bad()
        if dim.type in ("timestamp", "timestamptz"):
            raise bad()  # use the time range, which handles time zones
        try:
            values = [_coerce(v, dim.type) for v in f.values]
        except (ValueError, ArithmeticError) as e:
            raise bad() from e
        if f.op in ("in", "not_in"):
            test = exp.In(this=column, expressions=[self._param(v) for v in values])
            return exp.not_(test) if f.op == "not_in" else test
        if f.op == "contains":
            if dim.type != "string" or not values[0]:
                raise bad()
            literal = re.sub(r"([\\%_])", r"\\\1", values[0])
            return exp.ILike(this=column, expression=self._param(f"%{literal}%"))
        node = {"gt": exp.GT, "gte": exp.GTE, "lt": exp.LT, "lte": exp.LTE}[f.op]
        return node(this=column, expression=self._param(values[0]))

    # --- combine -------------------------------------------------------------------------------

    def _outer(self, union: exp.Expression, base: dict[str, Measure], keys: list[str]):
        q = self.query

        def known(measures: Iterable[Measure]) -> exp.Expression:
            """Whether there is anything. Without the right to see rows, there is not."""
            found = [exp.Max(this=_column("facts", b.id)) for b in measures]
            value = exp.func("COALESCE", *found) if len(found) > 1 else found[0]
            return exp.not_(exp.Is(this=value, expression=exp.null()))

        def value(measure_id: str, in_formula: bool = False) -> exp.Expression:
            m = self.model.get_measure(measure_id)
            if m.formula is not None:
                tree = formula.build(m.id, m.formula, lambda ref: value(ref, True))
                if in_formula:
                    return tree
                return exp.case().when(known(self.model.base_measures(m.id)), tree)
            out = exp.Max(this=_column("facts", measure_id))
            # Without refunds in a group, revenue minus refunds is the revenue, not unknown.
            counted = m.agg.startswith("count")
            if (counted and not m.balance) or (in_formula and (counted or m.agg == "sum")):
                return exp.func("COALESCE", out, exp.Literal.number(0))
            return out

        key_columns = [_column("facts", k) for k in keys]
        select = exp.select(
            *[c.as_(k, quoted=True) for c, k in zip(key_columns, keys, strict=True)],
            *[value(m).as_(m, quoted=True) for m in q.measures],
        ).from_(union.subquery("facts"))
        if key_columns:
            # Groups that only have rows of other kinds would be empty lines.
            select = select.group_by(*key_columns).having(known(base.values()))

        order = q.order_by
        if not order and keys:
            by_time = keys[0] == TIME
            order = [OrderBy(field=TIME if by_time else q.measures[0], desc=not by_time)]
        names = [*keys, *q.measures]
        for o in order:
            if o.field not in names:
                raise MetriglotError("INVALID_ORDER", field=o.field)
        # Remaining keys act as tie-breakers so that a truncated result is repeatable.
        listed = {o.field for o in order}
        order = [*order, *(OrderBy(field=k, desc=False) for k in keys if k not in listed)]
        terms = [
            exp.Ordered(
                this=exp.Literal.number(names.index(o.field) + 1), desc=o.desc, nulls_first=False
            )
            for o in order
        ]
        if terms:
            select = select.order_by(*terms)
        # One extra row reveals whether the result was cut off.
        return select.limit(q.limit + 1)

    def _columns(self, keys: list[str]) -> list[dict]:
        def label(item) -> str:
            return pick(item.label, self.locale, self.model.default_locale) or item.id

        out = []
        for k in keys:
            if k == TIME:
                out.append({"name": k, "type": "date", "grain": self.query.time.grain})
            else:
                _, d = self.model.get_field(k)
                item = {"name": k, "label": label(d), "type": d.type}
                if d.values:
                    item["values"] = d.value_labels(self.locale, self.model.default_locale)
                out.append(item)
        for mid in self.query.measures:
            m = self.model.get_measure(mid)
            item = {"name": mid, "label": label(m), "type": "number", "format": m.format}
            if m.better:
                item["better"] = m.better
            if m.format == "currency":
                # Formulas inherit the currency of the measures they are built from.
                base = self.model.base_measures(mid)
                for key in ("currency", "currency_field"):
                    found = {getattr(x, key) for x in (m, *base)} - {None}
                    if len(found) == 1:
                        item[key] = found.pop()
            out.append(item)
        return out


def _dedup(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _column(table: str, name: str) -> exp.Column:
    return exp.column(name, table=table, quoted=True)


def _coerce(value: object, kind: str) -> object:
    if kind == "boolean":
        if isinstance(value, bool):
            return value
        raise ValueError(value)
    if isinstance(value, bool):
        raise ValueError(value)
    if kind == "string":
        return str(value)
    if kind == "date":
        return date.fromisoformat(str(value))
    number = Decimal(str(value))
    if not number.is_finite() or (kind == "integer" and number != number.to_integral_value()):
        raise ValueError(value)
    return int(number) if kind == "integer" else number


def _guard(sql: str, allowed: set[tuple[str, str]], dialect: str) -> None:
    """Second line of defence: re-parse the output and accept only a read of known tables."""
    statements = sqlglot.parse(sql, read=dialect)
    ok = len(statements) == 1 and isinstance(statements[0], exp.Select)
    banned = (exp.Insert, exp.Update, exp.Delete, exp.DDL, exp.Command, exp.Into, exp.Lock)
    if not ok or statements[0].find(*banned):
        raise MetriglotError("UNSAFE_SQL")
    if any((t.db, t.name) not in allowed for t in statements[0].find_all(exp.Table)):
        raise MetriglotError("UNSAFE_SQL")
