"""Dashboards: saved cards that show current numbers for one period and one set of filters."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Literal
from uuid import UUID

from pydantic import Field, ValidationError

from .builder import _Body
from .compiler import Query, TimeRange
from .engine import Engine
from .i18n import MetriglotError
from .model import FieldRef, Filter, Model, Scalar
from .results import Compare, before, earlier, shift, shown, today

MONTHS = {"month": 1, "last_month": 1, "quarter": 3, "last_quarter": 3, "year": 12, "last_year": 12}


class Item(_Body):
    title: str = Field(min_length=1, max_length=200)
    request: Query
    view: Literal["number", "table", "bar", "line", "area", "pie"] | None = None
    width: Literal[2, 3, 4, 6, 8, 12] | None = None  # of 12 columns
    tall: bool = False


class Choice(_Body):
    field: FieldRef
    values: list[Scalar] = Field(default=[], max_length=100)
    # Clicked in a chart. Charts grouped by the field keep showing the others next to it.
    picked: bool = False


class Settings(_Body):
    """What the bar above the cards says."""

    # "own": every card keeps the dates it was saved with.
    period: Literal[
        "own", "last_7", "last_30", "last_90", "month", "last_month", "quarter", "last_quarter",
        "year", "last_year", "custom",
    ] = "own"  # fmt: skip
    start: date | None = None
    end: date | None = None
    compare: Compare = "none"
    filters: list[Choice] = Field(default=[], max_length=10)


class DashboardBody(_Body):
    id: UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    shared: bool = False
    items: list[Item] = Field(max_length=30)
    settings: Settings = Settings()


class RunBody(_Body):
    """A saved dashboard, or cards that are being edited."""

    id: UUID | None = None
    items: list[Item] | None = Field(default=None, max_length=30)
    settings: Settings | None = None


class ValuesBody(_Body):
    field: FieldRef


def dates(settings: Settings, now: date) -> tuple[date | None, date | None]:
    """The first and the last day. Periods end yesterday, because today is not complete."""
    kind = settings.period
    if kind == "own":
        return None, None
    if kind == "custom":
        return settings.start, settings.end
    last = now - timedelta(days=1)
    if kind.startswith("last_") and kind[5:].isdigit():
        return last - timedelta(days=int(kind[5:]) - 1), last
    months = MONTHS[kind]
    start = now.replace(month=now.month - (now.month - 1) % months, day=1)
    if kind.startswith("last_"):
        return shift(start, -months), start - timedelta(days=1)
    return start, max(last, start)


def _steps(model: Model, start: date | None, end: date) -> TimeRange:
    """Fine enough to see a movement, coarse enough to read. Only whole weeks, because the days
    of a part of a week would look like a drop."""
    days = (end - start).days if start else 10_000
    if not 45 < days <= 200:
        grain = "day" if days <= 45 else "month" if days <= 1100 else "quarter"
        return TimeRange(start=start, end=end, grain=grain)
    first = 0 if model.week_start == "monday" else 6
    start += timedelta(days=(first - start.weekday()) % 7)
    end -= timedelta(days=(end.weekday() + 1 - first) % 7)
    return TimeRange(start=start, end=end, grain="week")


def run(engine: Engine, items: list[Item], settings: Settings, locale: str | None) -> dict:
    now = today(engine.model)
    start, end = dates(settings, now)
    jobs = [_prepare(engine.model, item, settings, start, end) for item in items]
    compared = before(settings.compare, start, end or now, MONTHS.get(settings.period))

    # Numbers of the same rows come from one query, which keeps the database and the log calm.
    groups: dict[str, list[int]] = {}
    for i, (item, (request, _)) in enumerate(zip(items, jobs, strict=True)):
        key = f"{i}"
        if item.view == "number" and not request.dimensions:
            key = request.model_dump_json(include={"filters", "time"})
        groups.setdefault(key, []).append(i)

    out: list[dict] = [{}] * len(items)

    def work(members: list[int]) -> None:
        found = [jobs[i][0] for i in members]
        measures = list(dict.fromkeys(m for r in found for m in r.measures))
        try:
            whole = Query.model_validate(found[0].model_dump() | {"measures": measures})
            parts = _query(engine, items[members[0]], whole, settings, now, locale)
        except (MetriglotError, ValidationError) as e:
            if len(members) > 1:  # one of them is broken, or there are too many for one query
                for i in members:
                    work([i])
                return
            parts = {"error": e}
        for i in members:
            out[i] = _own(engine, jobs[i][0], parts, locale) if "error" not in parts else parts

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(work, groups.values()))
    return {
        "dates": {"start": start, "end": end},
        "before": {"start": compared[0], "end": compared[1]} if compared else None,
        "results": [
            {"title": item.title, "view": item.view, "ignored": ignored} | result
            for item, (_, ignored), result in zip(items, jobs, out, strict=True)
        ],
    }


def _prepare(
    model: Model, item: Item, settings: Settings, start: date | None, end: date | None
) -> tuple[Query, list[str]]:
    """The query of a card within the period and the filters, and which of them cannot apply."""
    request, ignored = item.request, []
    try:
        tables = {b.table for m in request.measures for b in model.base_measures(m)}
    except MetriglotError:
        return request, []  # the query itself will explain what is wrong
    if settings.period != "own" and (start or end):
        if all(model.get_table(t).time_field for t in tables):
            time = TimeRange(start=start, end=end)
            if request.time and request.time.grain:
                time = _steps(model, start, end or today(model))
            request = request.model_copy(update={"time": time})
        else:
            ignored.append("time")
    extra = []
    for choice in settings.filters:
        if not choice.values or (choice.picked and choice.field in request.dimensions):
            continue
        table = choice.field.partition(".")[0]
        if all(model.path(t, table) is not None for t in tables):
            extra.append(Filter(field=choice.field, values=choice.values))
        else:
            ignored.append(choice.field)
    return request.model_copy(update={"filters": [*request.filters, *extra]}), ignored


def _query(
    engine: Engine, item: Item, request: Query, settings: Settings, now: date, locale: str | None
) -> dict:
    """The rows, those of the time before, and for a number how it developed."""
    parts = {"now": engine.query(request, locale)}
    time = request.time or TimeRange()
    end = time.end or now
    if item.view == "number" and not request.dimensions and _dated(engine.model, request):
        steps = _steps(engine.model, time.start, end)
        parts["trend"] = engine.query(request.model_copy(update={"time": steps}), locale)
    months = MONTHS.get(settings.period)
    rows = parts["now"]["rows"]
    if then := earlier(engine, request, rows, settings.compare, now, locale, months):
        parts["before"] = then
    return parts


def _dated(model: Model, request: Query) -> bool:
    bases = [b for m in request.measures for b in model.base_measures(m)]
    return all(model.get_table(b.table).time_field for b in bases)


def _own(engine: Engine, request: Query, parts: dict, locale: str | None) -> dict:
    """What one card shows of a query that may have answered several."""
    wanted = {*request.measures, *request.dimensions, "time"}

    def rows(name: str) -> list[dict]:
        return [{k: v for k, v in r.items() if k in wanted} for r in parts[name]["rows"]]

    out = shown(engine, request, parts["now"] | {"rows": rows("now")}, locale)
    return out | {name: rows(name) for name in ("before", "trend") if name in parts}


def values(engine: Engine, ref: str, locale: str | None) -> list[dict]:
    """What a filter offers: the values with data, the most important ones first."""
    model = engine.model
    _, dim = model.get_field(ref)
    labels = dim.value_labels(locale, model.default_locale)
    for m in model.measures:
        bases = model.base_measures(m.id)
        table = model.get_field(ref)[0].id
        if any(model.path(b.table, table) is None or b.currency_field for b in bases):
            continue
        rows = engine.query(Query(measures=[m.id], dimensions=[ref], limit=300), locale)["rows"]
        found = [r[ref] for r in rows if r[ref] is not None]
        return [{"value": v, "label": labels.get(str(v), str(v))} for v in found]
    return []
