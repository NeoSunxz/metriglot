"""What people see of a query, and the same query for an earlier period.

Used by answers, dashboards and reports.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import sqlglot

from .compiler import Query, TimeRange, compile_query
from .engine import Engine
from .i18n import MetriglotError
from .model import Filter, Model

SHOWN_ROWS = 1000
Compare = Literal["none", "previous", "year"]


def today(model: Model) -> date:
    return datetime.now(ZoneInfo(model.timezone)).date()


def before(
    compare: Compare, start: date | None, end: date, months: int | None = None
) -> tuple[date, date] | None:
    """The dates to compare with: the period before, or the same one a year earlier.

    `months` is the length of a period that is not over yet. Whole months are compared with whole
    months, and anything else with as many days."""
    if compare == "none" or start is None or end < start:
        return None
    after = end + timedelta(days=1)
    if months is None and start.day == after.day == 1:
        months = (after.year - start.year) * 12 + after.month - start.month
    if compare == "year":
        months = 12
    if months is None:
        length = after - start
        return start - length, end - length
    return shift(start, -months), shift(end, -months)


def shift(day: date, months: int) -> date:
    """The same day of another month. The last day of a month stays the last day."""
    index = day.year * 12 + day.month - 1 + months
    first = date(index // 12, index % 12 + 1, 1)
    last = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    ends_month = (day + timedelta(days=1)).day == 1
    return last if ends_month else first.replace(day=min(day.day, last.day))


def earlier(
    engine: Engine,
    request: Query,
    rows: list[dict],
    compare: Compare,
    now: date,
    locale: str | None,
    months: int | None = None,
) -> dict | None:
    """What `request`, which returned `rows`, returns for the time before. None if there is
    nothing to compare: no start, or more than one thing to group by."""
    time = request.time or TimeRange()
    dates = before(compare, time.start, time.end or now, months)
    if dates is None or len(request.dimensions) + bool(time.grain) > 1:
        return None
    if time.grain == "week":  # weeks are compared with weeks
        end = time.end or now
        days = timedelta(days=364) if compare == "year" else end - time.start
        days += timedelta(days=-days.days % 7)
        dates = time.start - days, end - days
    update: dict = {"time": TimeRange(start=dates[0], end=dates[1], grain=time.grain)}
    if request.dimensions:
        # The same groups, even if others were at the top before.
        ref = request.dimensions[0]
        known = [r[ref] for r in rows if r[ref] is not None]
        if not known:
            return None
        update["filters"] = [*request.filters, Filter(field=ref, values=known)]
    found = engine.query(request.model_copy(update=update), locale)["rows"]
    return {"start": dates[0].isoformat(), "end": dates[1].isoformat(), "rows": found}


def run(engine: Engine, request: Query, compare: Compare, locale: str | None) -> dict:
    """The query and, if wanted, `before` with the earlier rows and `changes` in words."""
    if compare != "none":
        time = request.time or TimeRange()
        if time.start is None or len(request.dimensions) + bool(time.grain) > 1:
            detail = "compare needs time.start, and one dimension or a grain at most"
            raise MetriglotError("REQUEST_INVALID", detail=detail)
    output = engine.query(request, locale)
    found = earlier(engine, request, output["rows"], compare, today(engine.model), locale)
    if found is None:
        return output
    if not (request.time and request.time.grain):
        found["changes"] = _changes(engine, request, output["rows"], found["rows"])
    return output | {"compare": compare, "before": found}


def _changes(engine: Engine, request: Query, now: list[dict], then: list[dict]) -> list[dict]:
    """Calculated here, because an AI makes mistakes when it calculates."""
    old = {tuple(r[d] for d in request.dimensions): r for r in then}
    rates = {m for m in request.measures if engine.model.get_measure(m).format == "percent"}
    out = []
    for row in now:
        key = tuple(row[d] for d in request.dimensions)
        changed = dict(zip(request.dimensions, key, strict=True))
        for m in request.measures:
            a, b = row[m], old.get(key, {}).get(m)
            if a is None or b is None or (not b and m not in rates):
                continue
            if m in rates:
                changed[m] = f"{(a - b) * 100:+.1f} percentage points"
            else:
                changed[m] = f"{(a - b) / abs(b):+.1%}"
        out.append(changed)
    return out


def shown(engine: Engine, request: Query, output: dict, locale: str | None) -> dict:
    """What people see of a query: columns named in their language, rows and readable SQL."""
    compiled = compile_query(engine.model, request, locale)
    sql = compiled.sql
    for name, value in compiled.params.items():
        literal = str(value).replace("'", "''")
        sql = sql.replace(f"%({name})s", f"'{literal}'")
    out = {
        "request": request.model_dump(mode="json", exclude_defaults=True),
        "columns": compiled.columns,
        "rows": output["rows"][:SHOWN_ROWS],
        "truncated": output["truncated"] or len(output["rows"]) > SHOWN_ROWS,
        "sql": sqlglot.transpile(sql, read="postgres", write="postgres", pretty=True)[0],
    }
    if "before" in output:
        out |= {"compare": output["compare"], "before": output["before"]["rows"]}
    return out


def values(engine: Engine, ref: str, locale: str | None, text: str = "") -> list[dict]:
    """The values of a field that have data, the most important ones first. With `text`, only
    those that contain it, in what is stored or in what people call it."""
    model = engine.model
    _, dim = model.get_field(ref)
    labels = dim.value_labels(locale, model.default_locale)
    filters = []
    if text:
        wanted = text.casefold()
        known = [v for v, label in labels.items() if wanted in label.casefold()]
        if known:
            filters = [Filter(field=ref, values=known)]
        elif dim.type == "string":
            filters = [Filter(field=ref, op="contains", values=[text])]
        else:
            filters = [Filter(field=ref, values=[text])]
    for m in model.measures:
        bases = model.base_measures(m.id)
        table = model.get_field(ref)[0].id
        if any(model.path(b.table, table) is None or b.currency_field for b in bases):
            continue
        request = Query(measures=[m.id], dimensions=[ref], filters=filters, limit=300)
        rows = engine.query(request, locale)["rows"]
        found = [r[ref] for r in rows if r[ref] is not None]
        return [{"value": v, "label": labels.get(str(v), str(v))} for v in found]
    return []
