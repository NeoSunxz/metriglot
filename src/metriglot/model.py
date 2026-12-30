"""The semantic model: tables, relationships and measures.

Ids are stable ASCII names used by queries. Everything people read (labels, synonyms,
descriptions) is stored per locale, so adding a language never changes a query.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlglot import exp

from . import formula
from .i18n import MetriglotError, pick

Id = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=50)]
FieldRef = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")]
# '%' would collide with driver placeholders; control characters are never legitimate.
DbName = Annotated[str, Field(pattern=r"^[^%\x00-\x1f]+$", max_length=128)]
FieldType = Literal["string", "integer", "number", "boolean", "date", "timestamp", "timestamptz"]
Op = Literal["in", "not_in", "gt", "gte", "lt", "lte", "contains", "is_null", "not_null"]
Scalar = bool | int | float | str
TIME_TYPES = ("date", "timestamp", "timestamptz")


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Named(_Base):
    id: Id
    label: dict[str, str] = {}
    description: dict[str, str] = {}
    synonyms: dict[str, list[str]] = {}

    def names(self) -> list[str]:
        extra = [s for group in self.synonyms.values() for s in group]
        return [self.id, *self.label.values(), *extra]


class Dimension(_Named):
    column: DbName
    type: FieldType = "string"
    # What stored values mean: {DE: {en: Germany, zh-CN: 德国}}. Queries keep using the stored ones.
    values: dict[str, dict[str, str]] = Field(default={}, max_length=500)

    def value_labels(self, locale: str | None, default: str) -> dict[str, str]:
        """The stored value is the name in the default language, unless that has another one."""
        return {
            v: pick({default: v} | texts, locale, default) or v for v, texts in self.values.items()
        }


class Table(_Named):
    db_schema: DbName = Field("public", alias="schema")
    table: DbName
    primary_key: list[DbName] = Field(min_length=1)
    time_field: Id | None = None
    dimensions: list[Dimension] = []


class Relationship(_Base):
    """Many-to-one: many rows of `table` point to one row of `to`."""

    table: Id
    column: DbName
    to: Id
    to_column: DbName


class Filter(_Base):
    field: FieldRef
    op: Op = "in"
    values: list[Scalar] = []


class Measure(_Named):
    """Either an aggregation over a table, or a formula over other measures."""

    table: Id | None = None
    agg: Literal["sum", "count", "count_distinct", "avg", "min", "max"] | None = None
    column: DbName | None = None
    where: list[Filter] = []
    # A level such as staff, stock or money owed: rows repeat it for each date. Over a longer time
    # the last date counts, because adding up twelve months would be wrong.
    balance: bool = False
    formula: Annotated[str, Field(max_length=500)] | None = None
    format: Literal["number", "integer", "percent", "currency"] = "number"
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] | None = None
    currency_field: FieldRef | None = None
    # Whether more is good, to colour changes. Unset: a change is neither good nor bad.
    better: Literal["higher", "lower"] | None = None

    @model_validator(mode="after")
    def _shape(self) -> Measure:
        if self.formula is not None:
            own = (self.table, self.agg, self.column, self.where, self.currency_field, self.balance)
            if any(own):
                raise ValueError(
                    f"measure '{self.id}': a formula cannot be mixed with table fields"
                )
        elif not (self.table and self.agg):
            raise ValueError(f"measure '{self.id}': needs either 'formula' or 'table' and 'agg'")
        elif self.agg != "count" and not self.column:
            raise ValueError(f"measure '{self.id}': '{self.agg}' needs a column")
        if self.currency and self.currency_field:
            raise ValueError(f"measure '{self.id}': set 'currency' or 'currency_field', not both")
        return self


class Model(_Base):
    version: Literal[1]
    id: Id
    label: dict[str, str] = {}
    default_locale: str = "en"
    timezone: str = "UTC"
    week_start: Literal["monday", "sunday"] = "monday"
    # Deliberately has no default: exposing every row must be an explicit decision.
    row_security: Literal["enforced", "open"]
    tables: list[Table] = Field(min_length=1)
    relationships: list[Relationship] = []
    measures: list[Measure] = Field(min_length=1)
    # Suggested on the start page, each in several languages.
    questions: list[dict[str, str]] = Field(default=[], max_length=8)

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except Exception as e:
            raise ValueError(f"unknown time zone '{value}'") from e
        return value

    # --- lookups -------------------------------------------------------------------------

    def get_table(self, table_id: str) -> Table:
        for t in self.tables:
            if t.id == table_id:
                return t
        raise MetriglotError("UNKNOWN_TABLE", table=table_id)

    def get_field(self, ref: str) -> tuple[Table, Dimension]:
        table_id, _, field_id = ref.partition(".")
        for t in self.tables:
            for d in t.dimensions:
                if (t.id, d.id) == (table_id, field_id):
                    return t, d
        raise MetriglotError("UNKNOWN_FIELD", field=ref)

    def get_measure(self, measure_id: str) -> Measure:
        for m in self.measures:
            if m.id == measure_id:
                return m
        raise MetriglotError("UNKNOWN_MEASURE", measure=measure_id)

    def base_measures(self, measure_id: str, _seen: tuple[str, ...] = ()) -> list[Measure]:
        """The aggregations a measure is ultimately computed from."""
        if measure_id in _seen:
            raise MetriglotError("FORMULA_CYCLE", measure=measure_id)
        m = self.get_measure(measure_id)
        if m.formula is None:
            return [m]
        out: dict[str, Measure] = {}
        for ref in formula.references(m.id, m.formula):
            out |= {b.id: b for b in self.base_measures(ref, (*_seen, measure_id))}
        return list(out.values())

    def path(self, source: str, target: str) -> list[Relationship] | None:
        """The join path from a fact table to a lookup table, or None if unrelated."""
        found: list[list[Relationship]] = []

        def walk(node: str, trail: list[Relationship], seen: tuple[str, ...]) -> None:
            if node == target:
                found.append(trail)
                return
            for r in self.relationships:
                if r.table == node:
                    if r.to in seen:
                        raise MetriglotError("RELATIONSHIP_CYCLE", table=r.to)
                    walk(r.to, [*trail, r], (*seen, r.to))

        walk(source, [], (source,))
        if len(found) > 1:
            raise MetriglotError("AMBIGUOUS_PATH", source=source, target=target)
        return found[0] if found else None

    # --- validation ----------------------------------------------------------------------

    def check(self) -> None:
        """Validate cross references. Schema-level rules are checked by pydantic."""
        _unique([t.id for t in self.tables])
        _unique([m.id for m in self.measures])
        for t in self.tables:
            _unique([d.id for d in t.dimensions])
            if t.time_field:
                _, d = self.get_field(f"{t.id}.{t.time_field}")
                if d.type not in TIME_TYPES:
                    detail = f"time field '{t.id}.{d.id}' must be a date or timestamp"
                    raise MetriglotError("MODEL_INVALID", detail=detail)
        for r in self.relationships:
            self.get_table(r.table)
            if self.get_table(r.to).primary_key != [r.to_column]:
                raise MetriglotError("RELATIONSHIP_TARGET_NOT_KEY", target=r.to)
        for a in self.tables:
            for b in self.tables:
                self.path(a.id, b.id)
        self._check_formula_size()
        for m in self.measures:
            self.base_measures(m.id)
            if m.formula is not None:
                formula.build(m.id, m.formula, exp.column)
                continue
            table = self.get_table(m.table)
            if m.balance and not (
                table.time_field
                and self.get_field(f"{table.id}.{table.time_field}")[1].type == "date"
            ):
                detail = f"measure '{m.id}': a balance needs a table whose time field is a date"
                raise MetriglotError("MODEL_INVALID", detail=detail)
            refs = [f.field for f in m.where] + ([m.currency_field] if m.currency_field else [])
            for ref in refs:
                if self.path(m.table, self.get_field(ref)[0].id) is None:
                    raise MetriglotError("FIELD_NOT_REACHABLE", field=ref, measure=m.id)

    def _check_formula_size(self) -> None:
        """Formulas that build on each other can grow exponentially, so bound the result."""
        sizes: dict[str, int] = {}

        def size(measure_id: str, trail: tuple[str, ...]) -> int:
            if measure_id in trail:
                raise MetriglotError("FORMULA_CYCLE", measure=measure_id)
            if measure_id not in sizes:
                m = self.get_measure(measure_id)
                refs = formula.references(m.id, m.formula) if m.formula is not None else []
                sizes[measure_id] = 1 + sum(size(r, (*trail, measure_id)) for r in refs)
                if sizes[measure_id] > 500:
                    raise MetriglotError("FORMULA_TOO_LARGE", measure=measure_id)
            return sizes[measure_id]

        for m in self.measures:
            size(m.id, ())

    def to_data(self) -> dict:
        """The model as plain data, without unset values."""
        return self.model_dump(mode="json", by_alias=True, exclude_defaults=True)

    # --- what the AI sees ------------------------------------------------------------------

    def describe(self, locale: str | None = None) -> dict:
        """Names and meaning only. Physical tables, columns and SQL stay hidden."""

        def text(texts: dict[str, str]) -> str | None:
            return pick(texts, locale, self.default_locale)

        def entry(item: _Named, ref: str) -> dict:
            out = {"id": ref, "label": text(item.label) or item.id}
            if description := text(item.description):
                out["description"] = description
            return out

        measures = []
        for m in self.measures:
            base = self.base_measures(m.id)
            fields = [
                f"{t.id}.{d.id}"
                for t in self.tables
                for d in t.dimensions
                if all(self.path(b.table, t.id) is not None for b in base)
            ]
            item = entry(m, m.id) | {"format": m.format, "fields": fields}
            item["supports_time"] = all(self.get_table(b.table).time_field for b in base)
            for key in ("formula", "currency", "currency_field", "better", "balance"):
                if value := getattr(m, key):
                    item[key] = value
            measures.append(item)
        return {
            "id": self.id,
            "label": text(self.label) or self.id,
            "timezone": self.timezone,
            "week_start": self.week_start,
            "measures": measures,
            "fields": [
                entry(d, f"{t.id}.{d.id}")
                | {"type": d.type, "table": text(t.label) or t.id}
                | ({"values": d.value_labels(locale, self.default_locale)} if d.values else {})
                for t in self.tables
                for d in t.dimensions
            ],
        }

    def search(self, text: str, locale: str | None = None, limit: int = 10) -> list[dict]:
        """Find measures, fields and known values by name or synonym in any language."""
        needle = _normalize(text)
        if not needle:
            return []
        items: list[tuple[str, str, _Named]] = [("measure", m.id, m) for m in self.measures]
        items += [("field", f"{t.id}.{d.id}", d) for t in self.tables for d in t.dimensions]
        hits = []
        for kind, ref, item in items:
            score = max(_score(needle, _normalize(n)) for n in item.names())
            if score:
                label = pick(item.label, locale, self.default_locale) or item.id
                hits.append({"kind": kind, "id": ref, "label": label, "score": round(score, 2)})
        for t in self.tables:
            for d in t.dimensions:
                labels = d.value_labels(locale, self.default_locale)
                for value, texts in d.values.items():
                    if score := max(
                        _score(needle, _normalize(n)) for n in (value, *texts.values())
                    ):
                        hit = {"kind": "value", "id": f"{t.id}.{d.id}", "value": value}
                        hits.append(hit | {"label": labels[value], "score": round(score, 2)})
        return sorted(hits, key=lambda h: (-h["score"], h["id"]))[:limit]


def _unique(ids: list[str]) -> None:
    for i in ids:
        if ids.count(i) > 1:
            raise MetriglotError("DUPLICATE_ID", id=i)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\s_\-]+", " ", text).strip()


def _score(needle: str, name: str) -> float:
    if not name:
        return 0
    if needle == name:
        return 1
    # Substring matching also works for languages written without spaces. Single letters are
    # ignored for Latin text, where they match almost everything.
    short, long = sorted((needle, name), key=len)
    if short in long and (len(short) > 1 or not short.isascii()):
        return 0.9 * len(short) / len(long)
    return 0


def load(source: str | Path) -> Model:
    return parse(Path(source).read_text(encoding="utf-8"))


def parse(text: str) -> Model:
    import yaml

    try:
        return from_data(yaml.safe_load(text))
    except yaml.YAMLError as e:
        raise MetriglotError("MODEL_INVALID", detail=str(e)) from e


def from_data(data: object) -> Model:
    try:
        model = Model.model_validate(data)
    except ValidationError as e:
        detail = "; ".join(
            f"{'.'.join(map(str, x['loc'])) or 'model'}: {x['msg']}" for x in e.errors()
        )
        raise MetriglotError("MODEL_INVALID", detail=detail) from e
    model.check()
    return model
