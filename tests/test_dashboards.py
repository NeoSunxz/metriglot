"""Dashboards: periods, comparisons, filters and rights. Numbers are from examples/shop/seed.sql."""

from datetime import date

import psycopg
import pytest
from test_ask import COUNT, claude  # noqa: F401
from test_builder import code, make, sign_in  # noqa: F401
from test_workspace import BY_CURRENCY, team  # noqa: F401

from metriglot.dashboards import MONTHS, Settings, dates
from metriglot.results import before
from metriglot.store import Store

NOW = date(2026, 12, 26)
FEBRUARY = {"period": "custom", "start": "2026-02-01", "end": "2026-02-28", "compare": "previous"}


@pytest.mark.parametrize(
    ("period", "now", "expected", "previous"),
    [
        ("last_7", NOW, ("2026-12-19", "2026-12-25"), ("2026-12-12", "2026-12-18")),
        ("month", NOW, ("2026-12-01", "2026-12-25"), ("2026-11-01", "2026-11-25")),
        # Nothing is complete on the first day, so it shows that day.
        ("month", date(2026, 12, 1), ("2026-12-01", "2026-12-01"), ("2026-11-01", "2026-11-01")),
        ("last_month", NOW, ("2026-11-01", "2026-11-30"), ("2026-10-01", "2026-10-31")),
        ("quarter", NOW, ("2026-10-01", "2026-12-25"), ("2026-07-01", "2026-09-25")),
        ("last_quarter", NOW, ("2026-07-01", "2026-09-30"), ("2026-04-01", "2026-06-30")),
        ("quarter", date(2026, 2, 3), ("2026-01-01", "2026-02-02"), ("2025-10-01", "2025-11-02")),
        ("year", NOW, ("2026-01-01", "2026-12-25"), ("2025-01-01", "2025-12-25")),
        ("last_year", NOW, ("2025-01-01", "2025-12-31"), ("2024-01-01", "2024-12-31")),
    ],
)  # fmt: skip
def test_periods_end_yesterday_and_compare_as_many_days(period, now, expected, previous):
    found = dates(Settings(period=period), now)
    assert tuple(map(str, found)) == expected
    assert tuple(map(str, before("previous", *found, MONTHS.get(period)))) == previous


def test_whole_months_are_compared_with_whole_months():
    leap = date(2024, 2, 1), date(2024, 2, 29)
    assert before("year", *leap) == (date(2023, 2, 1), date(2023, 2, 28))
    assert before("previous", *leap) == (date(2024, 1, 1), date(2024, 1, 31))
    quarter = date(2026, 1, 1), date(2026, 3, 31)
    assert before("previous", *quarter) == (date(2025, 10, 1), date(2025, 12, 31))
    assert before("previous", date(2026, 1, 1), date(2026, 1, 9)) == (
        date(2025, 12, 23), date(2025, 12, 31),
    )  # fmt: skip


def number(measure):
    return {"view": "number", "request": {"measures": [measure]}}


def run(client, items, **settings):
    body = {"items": [{"title": "x"} | i for i in items], "settings": settings}
    response = client.post("/api/dashboard/run", json=body)
    assert response.is_success, response.text
    return response.json()


def test_numbers_come_with_the_time_before_and_a_trend(team, admin_dsn):  # noqa: F811
    admin, *_ = team
    numbers = [number("order_count"), number("refund_count")]
    chart = {"view": "bar", "request": COUNT[1] | {"dimensions": ["stores.name"]}}
    data = run(admin, [*numbers, chart], **FEBRUARY)
    assert data["before"] == {"start": "2026-01-01", "end": "2026-01-31"}
    orders, refunds, stores = data["results"]
    assert (orders["rows"], orders["before"]) == ([{"order_count": 3}], [{"order_count": 2}])
    assert (refunds["rows"], refunds["before"]) == ([{"refund_count": 3}], [{"refund_count": 0}])
    assert sum(r["order_count"] for r in orders["trend"]) == 3
    assert {r["stores.name"] for r in stores["before"]} <= {
        r["stores.name"] for r in stores["rows"]
    }
    # Both numbers came from the same three queries.
    with psycopg.connect(admin_dsn) as conn:
        found = conn.execute("SELECT count(*) FROM metriglot.queries WHERE source = 'dashboard'")
        assert found.fetchone()[0] == 5


def test_charts_of_some_months_show_whole_weeks(team):  # noqa: F811
    admin, *_ = team
    chart = {"view": "line", "request": COUNT[1] | {"time": {"grain": "month"}}}
    period = {"period": "custom", "start": "2026-01-01", "end": "2026-03-10", "compare": "previous"}
    (card,) = run(admin, [chart], **period)["results"]
    # January 5 is a Monday and March 8 a Sunday.
    assert card["request"]["time"] == {"start": "2026-01-05", "end": "2026-03-08", "grain": "week"}
    assert sum(r["order_count"] for r in card["rows"]) == 5 and card["before"] == []


def test_filters_reach_every_card_that_has_the_field(team):  # noqa: F811
    admin, *_ = team
    berlin = {"field": "stores.name", "values": ["Berlin"]}
    cards = [{"request": COUNT[1]}, {"request": COUNT[1] | {"dimensions": ["stores.name"]}}]
    total, stores = run(admin, cards, filters=[berlin])["results"]
    assert total["rows"] == [{"order_count": 2}] and len(stores["rows"]) == 1
    # A click filters the others. The chart itself keeps the bars to compare with.
    total, stores = run(admin, cards, filters=[berlin | {"picked": True}])["results"]
    assert total["rows"] == [{"order_count": 2}] and len(stores["rows"]) == 3
    # Refunds do not know the status of an order. The card says so instead of looking filtered.
    paid = {"field": "orders.status", "values": ["paid"]}
    refunds = {"request": {"measures": ["refund_count"]}}
    (card,) = run(admin, [refunds], filters=[paid])["results"]
    assert (card["rows"], card["ignored"]) == ([{"refund_count": 3}], ["orders.status"])


def test_filter_values_are_those_the_reader_may_see(team):  # noqa: F811
    admin, member, *_ = team

    def offered(client):
        body = {"field": "stores.name"}
        found = client.post("/api/dashboard/values", json=body).json()["values"]
        return {v["value"] for v in found}

    assert offered(admin) == {"上海店", "北京店", "Berlin"}
    assert offered(member) == {"上海店", "北京店"}


def test_readers_see_their_own_rows_and_only_authors_make_changes(team):  # noqa: F811
    admin, member, *_ = team
    items = [{"title": "Revenue", "request": BY_CURRENCY, "view": "bar", "width": 6}]
    board = {"title": "Weekly", "items": items, "settings": {"period": "last_year"}}
    saved = admin.post("/api/dashboard/save", json=board).json()
    assert member.get("/api/dashboards").json()["dashboards"] == []
    assert code(member.post("/api/dashboard/run", json=saved)) == "NOT_FOUND"
    share = saved | board | {"shared": True, "settings": {}}
    assert admin.post("/api/dashboard/save", json=share).is_success
    assert code(member.post("/api/dashboard/save", json=share)) == "FORBIDDEN"
    assert code(member.post("/api/dashboard/delete", json=saved)) == "FORBIDDEN"
    assert member.post("/api/dashboard", json=saved).json()["items"] == items

    def currencies(client):
        data = client.post("/api/dashboard/run", json=saved).json()
        return {r["orders.currency"] for r in data["results"][0]["rows"]}

    assert (currencies(admin), currencies(member)) == ({"CNY", "EUR"}, {"CNY"})
    assert admin.post("/api/dashboard/delete", json=saved).is_success
    assert admin.get("/api/dashboards").json()["dashboards"] == []


def test_a_broken_card_does_not_hide_the_others(team):  # noqa: F811
    admin, *_ = team
    broken, fine = run(admin, [number("gone"), number("order_count")])["results"]
    assert broken["error"]["code"] == "UNKNOWN_MEASURE" and fine["rows"] == [{"order_count": 5}]


def test_saved_reports_of_older_versions_become_dashboards(admin_dsn):
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS metriglot CASCADE")
        Store(admin_dsn, "shop", {})
        conn.execute("DROP TABLE metriglot.links, metriglot.reports")
        conn.execute("ALTER TABLE metriglot.dashboards DROP COLUMN settings")
        conn.execute("ALTER TABLE metriglot.dashboards RENAME TO reports")
        conn.execute(
            "INSERT INTO metriglot.reports (model_id, owner, author, title, items)"
            " VALUES ('shop', 'admin', 'admin', 'Kept', '[]')"
        )
    rows = Store(admin_dsn, "shop", {}).rows("SELECT title, settings FROM metriglot.dashboards")
    assert rows == [{"title": "Kept", "settings": {}}]
