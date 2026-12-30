"""The tools an AI agent gets, independent of how it is connected."""

# No postponed annotations here: they could not be resolved on bound methods.
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import TypeAdapter, ValidationError, validate_call

from .compiler import Filter, OrderBy, Query, TimeRange
from .engine import Engine
from .i18n import MetriglotError
from .model import FieldRef
from .results import Compare, run, values

SHOWN_VALUES = 50
INSTRUCTIONS = """\
Answer data questions using only the measures and fields defined in this model.
1. Call search_model with the user's own words, in their language.
   Call describe_model for the full list.
2. Call query with the ids you found. Do not guess ids.
   Before you filter by a name the user mentioned, such as a store, a product or a city, call
   find_values, unless the field lists its `values`: stored names are often spelled differently.
3. If no measure fits, say that it is not defined. Do not invent a definition or a number. Simple
   arithmetic on results is fine, such as a difference, or one measure as a share of another over
   the same period: show how it is calculated, and say that the model has no measure for it.
Never add up or average ratio measures across rows: query again at the level you need.
Rows this login may not see are left out without notice, so missing groups can mean no access.
A measure with `balance` is a level, such as staff or stock. Its value is that of the last date in
the period, so never add up its months.
If truncated is true, tell the user the result is incomplete.
Pass the user's language as locale, for example en, zh-CN, ja.
"""


@dataclass
class Tools:
    engine: Callable[[], Engine]  # looked up for each call: who is asking decides the login

    def all(self) -> dict[str, Callable[..., dict]]:
        return {f.__name__: f for f in self._functions()}

    def _functions(self) -> tuple[Callable[..., dict], ...]:
        return self.describe_model, self.search_model, self.find_values, self.query

    def schemas(self) -> list[dict]:
        """Tool definitions for the Messages API."""
        return [
            {
                "name": name,
                "description": " ".join(f.__doc__.split()),
                "input_schema": inline(TypeAdapter(f).json_schema()),
            }
            for name, f in self.all().items()
        ]

    def call(self, name: str, arguments: object) -> dict:
        """Run a tool with unchecked arguments. Mistakes are returned, so the AI can fix them."""
        try:
            return validate_call(self.all()[name])(**arguments)
        except (KeyError, TypeError):
            detail = f"unknown tool or arguments: {name}"
        except ValidationError as e:
            error = e.errors()[0]
            detail = f"{'.'.join(map(str, error['loc']))}: {error['msg']}"
        return {"error": MetriglotError("REQUEST_INVALID", detail=detail).to_dict()}

    def describe_model(self, locale: str | None = None) -> dict:
        """List every measure and field with its meaning, and which fields fit which measure."""
        return self.engine().model.describe(locale)

    def search_model(self, text: str, locale: str | None = None) -> dict:
        """Find measures and fields by name or synonym. Accepts any language in the model."""
        return {"matches": self.engine().model.search(text, locale)}

    def find_values(self, field: FieldRef, text: str = "", locale: str | None = None) -> dict:
        """Find the stored values of a field, to filter by them. `text` is a part of the name.

        `value` is what a filter needs, `label` is what people call it. Without `text`, or if
        nothing contains it, these are the most important values.
        """
        try:
            found = values(self.engine(), field, locale, text.strip())
            if found or not text.strip():
                return {"values": found[:SHOWN_VALUES]}
            others = values(self.engine(), field, locale)[:SHOWN_VALUES]
            return {"values": [], "note": f"Nothing contains '{text}'.", "others": others}
        except MetriglotError as e:
            return {"error": e.to_dict(locale)}

    def query(
        self,
        measures: list[str],
        dimensions: list[str] | None = None,
        filters: list[Filter] | None = None,
        time: TimeRange | None = None,
        order_by: list[OrderBy] | None = None,
        limit: int = 1000,
        compare: Compare = "none",
        locale: str | None = None,
    ) -> dict:
        """Query measures, optionally grouped by dimensions and by time grain.

        Dates in `time` are inclusive and use the model's time zone. Sort by a measure id, a
        dimension id, or `time`. Filter values must match the stored data exactly. Where a field
        lists `values`, use what stands before the colon, and show people what stands after it.
        `compare` adds the period before or the same period a year earlier, and the changes. It
        needs time.start, and one dimension or a grain at most.
        """
        try:
            request = Query(
                measures=measures,
                dimensions=dimensions or [],
                filters=filters or [],
                time=time,
                order_by=order_by or [],
                limit=limit,
            )
            return run(self.engine(), request, compare, locale)
        except MetriglotError as e:
            return {"error": e.to_dict(locale)}


def inline(schema: dict) -> dict:
    """Replace references by what they point to, because not every AI service resolves them."""
    definitions = schema.pop("$defs", {})

    def walk(node: object) -> object:
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return walk(definitions[node["$ref"].rpartition("/")[2]])
        return {k: walk(v) for k, v in node.items()}

    return walk(schema)
