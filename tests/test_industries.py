"""The three companies with sales, finance and staff: a manufacturer, a software firm, clinics."""

from datetime import date
from types import SimpleNamespace

import psycopg
import pytest
import test_example
from conftest import SHOP
from psycopg.conninfo import make_conninfo

from metriglot.builder import Builder, Check, load_checks
from metriglot.compiler import Query
from metriglot.dashboards import Item, Settings, run
from metriglot.engine import Engine
from metriglot.model import load
from metriglot.postgres import Limits, check_live, check_relationships
from metriglot.store import Store

demo = test_example.demo
NOVEMBER = {"start": "2026-11-01", "end": "2026-11-30"}


@pytest.fixture(scope="module", params=["manufacturer", "software", "clinics"])
def company(request, dsn, admin_dsn):
    """In its own database. Loaded in two steps, as when the demo is started twice."""
    name = f"metriglot_{request.param}"
    data = demo.example(request.param)
    model = load(SHOP.parent / request.param / "model.yaml")
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {name}")
        conn.execute(f"CREATE DATABASE {name}")

    def login(user=None):
        return make_conninfo(admin_dsn, dbname=name, **({"user": user} if user else {}))

    def ask(*measures, by=(), where=None, user="metriglot_all", **time):
        filters = [{"field": f, "values": [v]} for f, v in (where or {}).items()]
        request = {"measures": measures, "dimensions": by, "filters": filters, "time": time or None}
        return Engine(model, login(user)).query(Query.model_validate(request))["rows"]

    def past():
        year = {"start": "2026-01-01", "end": "2026-09-30", "grain": "month"}
        return ask("book_revenue", "spending", "headcount", "labour_cost", **year)

    with psycopg.connect(login(), autocommit=True) as conn:
        assert demo.fill(conn, data, date(2026, 10, 14))
        before = past()
        assert not demo.fill(conn, data, date(2026, 12, 25))
        assert before == past()  # new days change nothing in the past
    yield SimpleNamespace(name=request.param, data=data, model=model, login=login, ask=ask)
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE {name} WITH (FORCE)")


def test_known_numbers(company):
    model, login = company.model, company.login("metriglot_all")
    check_live(login, model, Limits())
    assert set(check_relationships(login, model, Limits())) == {"ok"}
    builder = Builder(Engine(model, login))
    checks = load_checks(SHOP.parent / company.name / "model.yaml")
    results = [builder._check(model, Check(**c)) for c in checks]
    assert [r["status"] for r in results] == ["match"] * 4


def test_every_measure_and_value_works_and_has_both_languages(company):
    model = company.model
    for m in model.measures:
        by = {b.currency_field for b in model.base_measures(m.id) if b.currency_field}
        assert company.ask(m.id, by=list(by), start="2026-01-01")[0][m.id] is not None, m.id
    for item in [*model.measures, *model.tables, *(d for t in model.tables for d in t.dimensions)]:
        assert item.label.keys() == {"en", "zh-CN"}, item.id
    with psycopg.connect(company.login()) as conn:
        for t in model.tables:
            for d in t.dimensions:
                if d.values:
                    sql = f"SELECT DISTINCT {d.column} FROM {company.data.SCHEMA}.{t.table}"
                    stored = {v for (v,) in conn.execute(sql) if v is not None}
                    assert stored <= d.values.keys(), f"{t.id}.{d.id}"


def test_the_books_agree_with_the_business(company):
    """Finance, sales and staff tell the same story: the books are made from the other tables."""
    sales = {"manufacturer": "revenue", "software": "invoiced", "clinics": "revenue"}[company.name]
    for month in ("2025-06", "2026-04", "2026-11"):
        time = {"start": f"{month}-01", "end": f"{month}-30"}
        row = company.ask("book_revenue", sales, "headcount", "pay_slips", **time)[0]
        assert row["book_revenue"] == pytest.approx(row[sales], rel=0.001), month
        # Who leaves during a month is paid for it, but is gone at its end.
        left = company.ask("leavers", **time)[0]["leavers"] or 0
        assert 0 <= row["pay_slips"] - row["headcount"] <= left, month


def test_the_other_login_sees_only_its_part(company):
    user = company.data.LOGINS[1]
    by, allowed, hidden = {
        "manufacturer": ("sites.name", None, ["profit", "labour_cost", "cash_balance"]),
        "software": ("regions.name", ["Europe"], ["profit", "labour_cost", "cash_balance"]),
        "clinics": ("clinics.city", ["Shanghai"], ["cash_balance"]),
    }[company.name]
    measure = {"software": "mrr"}.get(company.name, "revenue")
    mine = company.ask(measure, by=[by], user=user, **NOVEMBER)
    everyone = company.ask(measure, by=[by], **NOVEMBER)
    assert allowed is None and mine == everyone or [r[by] for r in mine] == allowed
    assert allowed is None or len(everyone) > 1
    for m in hidden:
        assert company.ask(m, user=user, **NOVEMBER) == [{m: None}], m


def test_dashboards_work(company):
    demo.add_dashboards(company.login(), company.data)
    demo.add_dashboards(company.login(), company.data)
    store = Store(company.login(), company.model.id, {})
    saved = store.rows("SELECT * FROM metriglot.dashboards WHERE model_id = %s", [company.model.id])
    assert len(saved) == 8 and len({b["title"] for b in saved}) == 8
    engine = Engine(company.model, company.login("metriglot_all"))
    for board in saved:
        items = [Item.model_validate(i) for i in board["items"]]
        settings = {"period": "custom", "start": "2026-10-01", "end": "2026-11-30"}
        settings = Settings.model_validate(board["settings"] | settings)
        for card in run(engine, items, settings, None)["results"]:
            assert "error" not in card and card["rows"], card["title"]
            assert all(any(v is not None for v in r.values()) for r in card["rows"]), card["title"]


def test_the_stories_in_the_readme_can_be_found(company):
    def one(measure, start, end, **where):
        where = {k.replace("__", "."): v for k, v in where.items()}
        return company.ask(measure, where=where, start=start, end=end)[0][measure]

    autumn, last_autumn = ("2026-10-01", "2026-11-30"), ("2025-10-01", "2025-11-30")
    spring, summer = ("2026-01-01", "2026-04-30"), ("2026-08-01", "2026-11-30")
    if company.name == "manufacturer":
        assert one("gross_margin", *spring) - one("gross_margin", *summer) > 0.03
        star = {"customers__name": "Xingyan Auto"}
        assert one("order_value", *autumn, **star) > 1.2 * one("order_value", *last_autumn, **star)
        owed = [one("overdue_receivables", *autumn, **w) for w in (star, {})]
        assert owed[0] > 0.5 * owed[1]
        inland = {"sites__name": "Chongqing"}
        assert one("overtime_per_person", *summer, **inland) > 1.7 * one(
            "overtime_per_person", *spring, **inland
        )
        rates = company.ask("scrap_rate", by=["lines.name"], start=summer[0], end=summer[1])
        assert max(rates, key=lambda r: r["scrap_rate"])["lines.name"] == "C2"
        waits = company.ask("stopped_minutes", by=["stoppages.reason"], start="2026-10-01")
        assert waits[0]["stoppages.reason"] == "missing material"
        late = company.ask("supplier_on_time_rate", by=["suppliers.name"], start="2026-10-01")
        worst = min(late, key=lambda r: r["supplier_on_time_rate"])
        assert worst["suppliers.name"] == "Jinghu Electronics"
        housings = {"products__family": "molded"}
        stock = [one("finished_stock", *t, **housings) for t in (autumn, last_autumn)]
        assert stock[0] > 2 * stock[1]
    elif company.name == "software":
        price = {"mrr_changes__reason": "price"}
        assert one("churned_customers", *summer, **price) > 3 * one(
            "churned_customers", *spring, **price
        )
        asia, seen = {"regions__name": "Asia Pacific"}, {}
        for m in ("response_time", "satisfaction"):
            seen[m] = one(m, *summer, **asia) / one(m, *spring, **asia)
        assert seen["response_time"] > 2.5 and seen["satisfaction"] < 0.9
        america = {"reps__team": "Americas"}
        assert one("won_per_seller", *summer, **america) < 0.8 * one(
            "won_per_seller", *spring, **america
        )
        used = company.ask("spending_vs_budget", by=["accounts.name"], start="2026-01-01")
        assert used[0]["accounts.name"] == "AI models" and used[0]["spending_vs_budget"] > 2
        partners = {"regions__name": "Europe", "opportunities__source": "partner"}
        assert one("won_deals", *summer, **partners) > 3 * one("won_deals", *spring, **partners)
        assert one("cash_balance", *autumn) < 0.6 * one("cash_balance", *last_autumn)
    else:
        bones = {"clinics__name": "Shanghai Jing'an", "doctors__specialty": "orthopedics"}
        assert one("revenue", *summer, **bones) < 0.65 * one("revenue", *spring, **bones)
        children = {"doctors__specialty": "pediatrics", "appointments__booked_through": "app"}
        assert one("missed_rate", *autumn, **children) > 2 * one("missed_rate", *spring, **children)
        south = {"clinics__name": "Shenzhen Nanshan"}
        assert one("waiting_time", *autumn, **south) > 2 * one("waiting_time", *spring, **south)
        assert one("rating", *autumn, **south) < one("rating", *spring, **south) - 0.5
        linden = {"claims__insurer": "Linden Health"}
        assert one("refusal_rate", *autumn, **linden) > 3 * one("refusal_rate", *spring, **linden)
        drugs = {"charges__category": "drugs"}
        margin = [one("margin", *t, **drugs) for t in (("2026-01-01", "2026-03-31"), summer)]
        assert margin[0] - margin[1] > 0.08
