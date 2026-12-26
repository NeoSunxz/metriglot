import pytest
from pydantic import ValidationError

from metriglot.compiler import Query, _guard, compile_query
from metriglot.i18n import MetriglotError


def compile_(model, **query):
    return compile_query(model, Query.model_validate(query))


def test_values_are_bound_not_inlined(model):
    attack = "x'; DROP TABLE shop.orders; --"
    c = compile_(
        model, measures=["order_count"], filters=[{"field": "stores.name", "values": [attack]}]
    )
    assert "DROP" not in c.sql
    assert attack in c.params.values()


def test_contains_looks_for_the_text_itself(model):
    c = compile_(
        model,
        measures=["order_count"],
        filters=[{"field": "stores.name", "op": "contains", "values": ["50%_off"]}],
    )
    assert "ILIKE" in c.sql and r"%50\%\_off%" in c.params.values()


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ({"measures": ["profit"]}, "UNKNOWN_MEASURE"),
        ({"measures": ["order_count"], "dimensions": ["stores.nope"]}, "UNKNOWN_FIELD"),
        ({"measures": ["refund_rate"], "dimensions": ["orders.status"]}, "FIELD_NOT_REACHABLE"),
        (
            {
                "measures": ["refund_rate"],
                "filters": [{"field": "orders.status", "values": ["paid"]}],
            },
            "FIELD_NOT_REACHABLE",
        ),
        ({"measures": ["revenue"]}, "MIXED_CURRENCY"),
        ({"measures": ["average_order_value"]}, "MIXED_CURRENCY"),
        (
            {"measures": ["order_count"], "dimensions": ["orders.ordered_at"]},
            "TIMESTAMP_NOT_GROUPABLE",
        ),
        (
            {"measures": ["order_count"], "time": {"start": "2026-02-01", "end": "2026-01-01"}},
            "INVALID_TIME_RANGE",
        ),
        ({"measures": ["order_count"], "order_by": [{"field": "revenue"}]}, "INVALID_ORDER"),
        (
            {"measures": ["order_count"], "filters": [{"field": "stores.name", "values": []}]},
            "INVALID_FILTER",
        ),
    ],
)
def test_bad_requests(model, query, code):
    with pytest.raises(MetriglotError) as e:
        compile_(model, **query)
    assert e.value.code == code


@pytest.mark.parametrize(
    "query",
    [
        {"measures": []},
        {"measures": ["order_count"], "limit": 1_000_000},
        {"measures": ["order_count"], "sql": "select 1"},
        {"measures": ['x"; select 1']},
    ],
)
def test_requests_outside_the_schema(query):
    with pytest.raises(ValidationError):
        Query.model_validate(query)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1; SELECT 2",
        "DELETE FROM shop.orders",
        "SELECT * FROM pg_catalog.pg_authid",
        "SELECT * INTO x FROM shop.orders",
        "SELECT * FROM shop.orders FOR UPDATE",
        "WITH d AS (DELETE FROM shop.orders RETURNING *) SELECT 1 FROM shop.orders",
    ],
)
def test_guard_rejects(sql):
    with pytest.raises(MetriglotError):
        _guard(sql, {("shop", "orders")}, "postgres")
