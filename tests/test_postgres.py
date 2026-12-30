"""Results are compared with numbers worked out by hand from examples/shop/seed.sql."""

import asyncio
import json

import psycopg
import pytest
import yaml
from conftest import SHOP
from mcp import Client

from metriglot import postgres
from metriglot.compiler import Query
from metriglot.engine import Engine
from metriglot.i18n import MetriglotError
from metriglot.model import Model, from_data, load, parse
from metriglot.server import build_server


def run(model, dsn, **query):
    return Engine(model, dsn).query(Query.model_validate(query))


def table(result):
    return [tuple(row.values()) for row in result["rows"]]


def test_time_zone_decides_the_month(model, dsn):
    # Order 2 is January in UTC but February in Shanghai.
    result = run(model, dsn("metriglot_all"), measures=["order_count"], time={"grain": "month"})
    assert table(result) == [("2026-01-01", 2), ("2026-02-01", 3)]


def test_time_range_is_inclusive_and_uses_the_time_zone(model, dsn):
    def count(start, end):
        time = {"start": start, "end": end}
        return run(model, dsn("metriglot_all"), measures=["order_count"], time=time)["rows"][0]

    assert count("2026-01-01", "2026-01-31") == {"order_count": 2}
    assert count("2026-02-01", "2026-02-01") == {"order_count": 2}


@pytest.mark.parametrize(("start", "week"), [("monday", "2026-01-26"), ("sunday", "2026-02-01")])
def test_week_start(model, dsn, start, week):
    # 2026-02-01 is a Sunday.
    m = model.model_copy(update={"week_start": start})
    time = {"start": "2026-02-01", "end": "2026-02-01", "grain": "week"}
    result = run(m, dsn("metriglot_all"), measures=["order_count"], time=time)
    assert table(result) == [(week, 2)]


def test_ratio_is_recomputed_at_each_level(model, dsn):
    result = run(
        model,
        dsn("metriglot_all"),
        measures=["revenue", "order_count", "average_order_value"],
        dimensions=["orders.currency"],
    )
    assert table(result) == [("CNY", 600, 3, 200), ("EUR", 120, 2, 60)]


def test_two_fact_tables_do_not_inflate_totals(model, dsn):
    # Shanghai has 2 paid orders and 2 refunds. A direct join would count 4 of each.
    result = run(
        model,
        dsn("metriglot_all"),
        measures=["order_count", "refund_count", "refund_rate"],
        dimensions=["stores.name"],
        order_by=[{"field": "stores.name", "desc": False}],
    )
    rows = {r["stores.name"]: r for r in result["rows"]}
    assert rows["上海店"] == {
        "stores.name": "上海店", "order_count": 2, "refund_count": 2, "refund_rate": 1,
    }  # fmt: skip
    assert rows["Berlin"]["refund_rate"] == 0.5
    assert rows["北京店"]["refund_count"] == 0


@pytest.fixture
def staffed(model, dsn, admin_dsn):
    """Staff of each store at the end of each month: Berlin closes in March."""
    staff = [("01-31", 1, 4), ("01-31", 2, 2), ("02-28", 1, 5), ("02-28", 2, 2), ("03-31", 1, 6)]
    dsn("metriglot_all")  # makes sure that the schema is there
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(
            "CREATE TABLE shop.staff (counted_on date, store_id int, person int, pay int,"
            " PRIMARY KEY (counted_on, store_id, person))"
        )
        conn.execute("ALTER TABLE shop.staff ENABLE ROW LEVEL SECURITY")
        conn.execute("CREATE POLICY all_rows ON shop.staff TO metriglot_all USING (true)")
        conn.execute("GRANT SELECT ON shop.staff TO metriglot_all, metriglot_cn")
        for day, store, people in staff:
            conn.execute(
                "INSERT INTO shop.staff SELECT %s, %s, n, 10 FROM generate_series(1, %s) n",
                [f"2026-{day}", store, people],
            )
        data = model.to_data()
        fields = [{"id": "counted_on", "column": "counted_on", "type": "date"}]
        data["tables"].append(
            {"id": "staff", "schema": "shop", "table": "staff", "time_field": "counted_on"}
            | {"primary_key": ["counted_on", "store_id", "person"], "dimensions": fields}
        )
        data["relationships"].append(
            {"table": "staff", "column": "store_id", "to": "stores", "to_column": "id"}
        )
        level = {"table": "staff", "balance": True}
        data["measures"] += [
            {"id": "headcount", "agg": "count"} | level,
            {"id": "people", "agg": "count_distinct", "column": "person"} | level,
            {"id": "pay", "agg": "sum", "column": "pay"} | level,
            {"id": "orders_per_head", "formula": "[order_count] / [headcount]"},
        ]
        yield from_data(data)
        conn.execute("DROP TABLE shop.staff")


def test_a_balance_is_that_of_the_last_date(staffed, dsn):
    def ask(*measures, by=(), login="metriglot_all", **time):
        request = {"measures": measures, "dimensions": by, "time": time or None}
        return table(run(staffed, dsn(login), **request))

    assert ask("headcount", "people", "pay") == [(6, 6, 60)]
    assert ask("headcount", "pay", start="2026-01-01", end="2026-03-15") == [(7, 70)]
    assert ask("headcount", grain="month") == [
        ("2026-01-01", 6), ("2026-02-01", 7), ("2026-03-01", 6),
    ]  # fmt: skip
    assert ask("headcount", grain="quarter", end="2026-02-28") == [("2026-01-01", 7)]
    # Berlin had staff in this time, but none on the last date.
    assert ask("headcount", by=["stores.name"]) == [("上海店", 6)]
    assert ask("orders_per_head", start="2026-01-01", end="2026-02-28") == [(pytest.approx(5 / 7),)]
    # Nothing was counted, or this login may not see it. That is not the same as zero.
    assert ask("headcount", start="2026-04-01") == [(None,)]
    assert ask("headcount", login="metriglot_cn") == [(None,)]


def test_groups_without_a_value_are_left_out(model, dsn):
    data = model.to_data()
    paid = [{"field": "orders.status", "values": ["paid"]}]
    data["measures"].append(
        {"id": "paid", "table": "orders", "agg": "sum", "column": "amount", "where": paid}
    )
    query = {"measures": ["paid"], "dimensions": ["orders.status"]}
    assert table(run(from_data(data), dsn("metriglot_all"), **query)) == [("paid", 720)]


def test_a_formula_without_any_rows_is_empty(model, dsn):
    def total(measure, stored):
        return {"id": measure, "table": stored, "agg": "sum", "column": "amount"}

    data = model.to_data()
    data["measures"] += [
        total("sold", "orders"),
        total("returned", "refunds"),
        {"id": "kept", "formula": "[sold] - [returned]"},
    ]

    def kept(*stores):
        filters = [{"field": "stores.name", "values": stores}]
        return table(run(from_data(data), dsn("metriglot_all"), measures=["kept"], filters=filters))

    assert kept("北京店") == [(200,)]  # nothing was returned there
    assert kept("nowhere") == [(None,)]


def test_division_by_zero_is_null(model, dsn):
    filters = [{"field": "stores.name", "values": ["nowhere"]}]
    result = run(model, dsn("metriglot_all"), measures=["refund_rate"], filters=filters)
    assert table(result) == [(None,)]


def test_formulas_count_a_missing_sum_as_zero(dsn):
    # Berlin has no refund in January: the net amount is the amount sold, the refund stays empty.
    data = yaml.safe_load((SHOP / "model.yaml").read_text(encoding="utf-8"))
    data["measures"] += [
        {"id": "sold", "table": "orders", "agg": "sum", "column": "amount"},
        {"id": "refunded", "table": "refunds", "agg": "sum", "column": "amount"},
        {"id": "net", "formula": "[sold] - [refunded]"},
    ]
    result = run(
        parse(yaml.safe_dump(data, allow_unicode=True)),
        dsn("metriglot_all"),
        measures=["refunded", "net"],
        dimensions=["stores.name"],
        filters=[{"field": "stores.name", "values": ["Berlin"]}],
        time={"grain": "month"},
    )
    assert table(result) == [("2026-01-01", "Berlin", None, 50), ("2026-02-01", "Berlin", 70, 0)]


def test_formula_precedence(dsn):
    data = yaml.safe_load((SHOP / "model.yaml").read_text(encoding="utf-8"))
    formula = "-([order_count] - 1) * 2 / (4 - 2) - 1 - 1"
    data["measures"].append({"id": "x", "formula": formula})
    result = run(parse(yaml.safe_dump(data)), dsn("metriglot_all"), measures=["x"])
    assert table(result) == [(-6,)]


def test_truncation_is_reported(model, dsn):
    query = {"measures": ["order_count"], "dimensions": ["stores.name"]}
    cut = run(model, dsn("metriglot_all"), **query, limit=2)
    assert (len(cut["rows"]), cut["truncated"]) == (2, True)
    assert run(model, dsn("metriglot_all"), **query, limit=3)["truncated"] is False


def test_row_level_security_by_login(model, dsn):
    query = {"measures": ["order_count"], "dimensions": ["stores.country"]}
    assert table(run(model, dsn("metriglot_all"), **query)) == [("CN", 3), ("DE", 2)]
    assert table(run(model, dsn("metriglot_cn"), **query)) == [("CN", 3)]


def test_logins_that_bypass_row_security_are_refused(model, admin_dsn, dsn):
    dsn("metriglot_all")
    with pytest.raises(MetriglotError) as e:
        run(model, admin_dsn, measures=["order_count"])
    assert e.value.code == "UNSAFE_LOGIN"


def test_missing_policy_is_refused(model, admin_dsn, dsn):
    login = dsn("metriglot_all")
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("ALTER TABLE shop.refunds DISABLE ROW LEVEL SECURITY")
        try:
            with pytest.raises(MetriglotError) as e:
                run(model, login, measures=["order_count"])
        finally:
            conn.execute("ALTER TABLE shop.refunds ENABLE ROW LEVEL SECURITY")
    assert e.value.code == "ROW_SECURITY_MISSING"


def test_session_is_read_only_and_times_out(admin_dsn):
    with pytest.raises(MetriglotError) as e:
        with postgres.session(admin_dsn, postgres.Limits()) as conn:
            conn.execute("CREATE TABLE nope (id int)")
    assert e.value.params["sqlstate"] == "25006"
    with pytest.raises(MetriglotError) as e:
        with postgres.session(admin_dsn, postgres.Limits(timeout_seconds=1)) as conn:
            conn.execute("SELECT pg_sleep(5)")
    assert e.value.code == "QUERY_TIMEOUT"


def test_expensive_queries_are_stopped(model, dsn):
    engine = Engine(model, dsn("metriglot_all"), postgres.Limits(max_cost=0.1))
    with pytest.raises(MetriglotError) as e:
        engine.query(Query(measures=["order_count"]))
    assert e.value.code == "QUERY_TOO_EXPENSIVE"


def test_check_live(model, dsn):
    postgres.check_live(dsn("metriglot_all"), model, postgres.Limits())


def test_draft_is_a_valid_model(admin_dsn, dsn):
    data, warnings = postgres.draft(dsn("metriglot_all"), "shop", postgres.Limits())
    draft = Model.model_validate(data)
    draft.check()
    assert warnings == []
    assert {(r.table, r.to) for r in draft.relationships} == {
        ("orders", "stores"),
        ("refunds", "stores"),
    }
    assert draft.get_table("orders").time_field == "ordered_at"


def test_draft_handles_other_scripts_and_double_foreign_keys(admin_dsn, dsn):
    dsn("metriglot_all")
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(
            'CREATE SCHEMA odd; CREATE TABLE odd."城市" (id int PRIMARY KEY, "名称" text);'
            "CREATE TABLE odd.trips (id int PRIMARY KEY,"
            ' origin int REFERENCES odd."城市", target int REFERENCES odd."城市");'
            "CREATE TABLE odd.nokey (a int)"
        )
    data, warnings = postgres.draft(admin_dsn, "odd", postgres.Limits())
    Model.model_validate(data).check()
    assert len(data["relationships"]) == 1
    assert len(warnings) == 2
    assert "城市" in {t["label"]["en"] for t in data["tables"]}


def test_audit_log(model, dsn, tmp_path):
    path = tmp_path / "audit.jsonl"
    engine = Engine(model, dsn("metriglot_all"), audit_path=path)
    engine.query(Query(measures=["order_count"]))
    with pytest.raises(MetriglotError):
        engine.query(Query(measures=["revenue"]))
    ok, failed = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    assert (ok["status"], ok["rows"]) == ("ok", 1) and ok["sql"].startswith("SELECT")
    assert failed["error"] == "MIXED_CURRENCY"


def test_mcp_tools(dsn):
    engine = Engine(load(SHOP / "model.yaml"), dsn("metriglot_cn"))

    async def go():
        async with Client(build_server(engine)) as client:

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.is_error, result
                return json.loads(result.content[0].text)

            names = {t.name for t in (await client.list_tools()).tools}
            assert names == {"describe_model", "search_model", "find_values", "query"}
            assert (await call("search_model", text="销售额"))["matches"][0]["id"] == "revenue"
            good = await call(
                "query", measures=["revenue"], dimensions=["orders.currency"], locale="zh-CN"
            )
            assert good["rows"] == [{"orders.currency": "CNY", "revenue": 600}]
            assert good["columns"][1]["label"] == "营收"
            store = await call("find_values", field="stores.name", text="上海")
            assert [v["value"] for v in store["values"]] == ["上海店"]
            # Rows of other countries stay hidden here, too.
            none = await call("find_values", field="stores.name", text="berlin")
            assert none["values"] == [] and "Berlin" not in json.dumps(none["others"])
            bad = await call("query", measures=["revenue"], locale="zh-CN")
            assert bad["error"]["code"] == "MIXED_CURRENCY"
            assert "多种货币" in bad["error"]["message"]

    asyncio.run(go())
