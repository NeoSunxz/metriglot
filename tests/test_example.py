"""The larger example used by the demo: its data, its model and the dashboards it starts with."""

import sys
from datetime import date

import psycopg
import pytest
from conftest import SHOP
from psycopg.conninfo import make_conninfo

from metriglot.builder import Builder, Check, load_checks
from metriglot.cli import main
from metriglot.compiler import Query
from metriglot.dashboards import Item, Settings, run
from metriglot.engine import Engine
from metriglot.model import from_data, load
from metriglot.postgres import Limits, check_live, check_relationships, draft
from metriglot.store import Store

RETAIL = SHOP.parent / "retail"
sys.path.insert(0, str(RETAIL.parent))
import load as demo  # noqa: E402

DATA = demo.example("retail")

LAST = date(2026, 12, 25)
AUTUMN = {"start": "2026-10-01", "end": "2026-12-15"}


@pytest.fixture(scope="module")
def retail(dsn, admin_dsn):
    """In its own database. Loaded in two steps, as when the demo is started twice."""
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS metriglot_retail")
        conn.execute("CREATE DATABASE metriglot_retail")

    def login(user=None):
        return make_conninfo(
            admin_dsn, dbname="metriglot_retail", **({"user": user} if user else {})
        )

    with psycopg.connect(login(), autocommit=True) as conn:
        assert demo.fill(conn, DATA, date(2026, 10, 14))
        assert not demo.fill(conn, DATA, LAST)
        assert not demo.fill(conn, DATA, LAST)
    yield login
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("DROP DATABASE metriglot_retail WITH (FORCE)")


@pytest.fixture(scope="module")
def ask(retail):
    engine = Engine(load(RETAIL / "model.yaml"), retail("metriglot_all"))

    def rows(*measures, by=(), where=None, order=None, **time):
        filters = [{"field": f, "values": [v]} for f, v in (where or {}).items()]
        request = {"measures": measures, "dimensions": by, "filters": filters, "time": time or None}
        request["order_by"] = [order] if order else []
        return engine.query(Query.model_validate(request))["rows"]

    return rows


def test_known_numbers_and_their_causes(retail):
    """Also shows that days loaded later get the same rows as days loaded at once."""
    model = load(RETAIL / "model.yaml")
    check_live(retail("metriglot_all"), model, Limits())
    assert set(check_relationships(retail("metriglot_all"), model, Limits())) == {"ok"}
    builder = Builder(Engine(model, retail("metriglot_all")))
    results = [builder._check(model, Check(**c)) for c in load_checks(RETAIL / "model.yaml")]
    assert [r["status"] for r in results] == ["match", "differs", "differs", "match"]
    assert [r["hints"][0]["cause"] for r in results[1:3]] == ["timezone", "condition"]


def test_every_measure_works_and_has_both_languages(retail, ask):
    model = load(RETAIL / "model.yaml")
    for m in model.measures:
        by = [m.currency_field] if m.currency_field else []
        assert ask(m.id, by=by, start="2026-01-01")[0][m.id] > 0, m.id
    for item in [*model.measures, *model.tables, *(d for t in model.tables for d in t.dimensions)]:
        assert item.label.keys() == {"en", "zh-CN"}, item.id


def test_every_stored_value_has_a_translation(retail):
    model = load(RETAIL / "model.yaml")
    with psycopg.connect(retail()) as conn:
        for t in model.tables:
            for d in t.dimensions:
                if d.values:
                    sql = f"SELECT DISTINCT {d.column} FROM retail.{t.table}"
                    stored = {v for (v,) in conn.execute(sql) if v is not None}
                    assert stored == d.values.keys(), f"{t.id}.{d.id}"


def test_the_stories_in_the_readme_can_be_found(ask):
    boots = ask("refund_rate", by=["stores.country", "products.name"], **AUTUMN)[0]
    assert (boots["stores.country"], boots["products.name"]) == ("DE", "Hiking Boots")
    germany = {"stores.country": "DE", "products.name": "Hiking Boots"}
    reasons = ask("refunded_units", by=["refunds.reason"], where=germany, **AUTUMN)
    assert reasons[0]["refunds.reason"] == "quality"

    worst = ask(
        "target_achievement",
        by=["stores.name"],
        order={"field": "target_achievement", "desc": False},
        **{"start": "2026-10-01", "end": "2026-11-30"},
    )
    assert [r["stores.name"] for r in worst[:2]] == ["深圳南山店", "北京朝阳店"]
    assert worst[1]["target_achievement"] < 0.75 < worst[2]["target_achievement"]

    def change(store, *measures):
        at = {"stores.name": store}
        before = ask(*measures, where=at, start="2025-10-01", end="2025-11-30")[0]
        after = ask(*measures, where=at, start="2026-10-01", end="2026-11-30")[0]
        return [after[m] / before[m] for m in measures]

    visitors, conversion = change("深圳南山店", "visitors", "conversion_rate")
    assert visitors < 0.7 and 0.9 < conversion < 1.1
    visitors, conversion, sold_out = change(
        "北京朝阳店", "visitors", "conversion_rate", "sold_out_rate"
    )
    assert visitors > 0.95 and conversion < 0.95 and sold_out > 2
    cost, returns = change("Onlineshop Deutschland", "ad_cost", "ad_return")
    assert cost > 2 and returns < 0.6

    channels = ask("refund_rate", "gross_margin", by=["stores.channel"], start="2026-01-01")
    assert channels[0]["stores.channel"] == "douyin"
    assert min(channels, key=lambda r: r["gross_margin"])["stores.channel"] == "douyin"

    jackets = {"products.category": "jackets"}
    spring = ask("gross_margin", where=jackets, start="2026-04-01", end="2026-06-30")
    summer = ask("gross_margin", where=jackets, start="2026-07-01", end="2026-09-30")
    assert spring[0]["gross_margin"] - summer[0]["gross_margin"] > 0.05


def test_the_china_login_sees_only_china(retail):
    engine = Engine(load(RETAIL / "model.yaml"), retail("metriglot_cn"))
    for measure in ("revenue", "refund_amount", "visitors", "sales_target", "ad_cost"):
        rows = engine.query(Query(measures=[measure], dimensions=["stores.country"]))["rows"]
        assert [r["stores.country"] for r in rows] == ["CN"], measure
    everyone = Engine(engine.model, retail("metriglot_all"))
    members = [e.query(Query(measures=["new_members"]))["rows"][0] for e in (engine, everyone)]
    assert members[0]["new_members"] < members[1]["new_members"]


def test_the_demo_starts_with_dashboards_that_work(retail):
    demo.add_dashboards(retail(), DATA)
    model = load(RETAIL / "model.yaml")
    store = Store(retail(), model.id, model.to_data())
    saved = store.rows("SELECT * FROM metriglot.dashboards")
    assert len(saved) == 6
    engine = Engine(model, retail("metriglot_all"))
    for board in saved:
        items = [Item.model_validate(i) for i in board["items"]]
        settings = {"period": "custom", "start": "2026-10-01", "end": "2026-11-30"}
        settings = Settings.model_validate(board["settings"] | settings)
        for card in run(engine, items, settings, None)["results"]:
            groups = len(card["columns"]) - len(card["request"]["measures"])
            assert card["rows"] and ("before" in card or groups > 1), card["title"]
    # A new version of the examples replaces them, except where somebody made changes.
    change = "UPDATE metriglot.dashboards SET updated_at = now() + interval '1 s' WHERE title = %s"
    store.run(change, ["经营概览"])
    demo.add_dashboards(retail(), DATA)
    assert len(store.rows("SELECT FROM metriglot.dashboards")) == 6
    store.set_setting("examples", 1)
    demo.add_dashboards(retail(), DATA)
    titles = [r["title"] for r in store.rows("SELECT title FROM metriglot.dashboards")]
    assert sorted(titles).count("经营概览") == 2 and titles.count("利润与退款") == 1


def test_another_example_in_the_same_database_gets_its_dashboards_too(retail):
    demo.add_dashboards(retail(), DATA)
    demo.add_dashboards(retail(), demo.example("software"))
    saved = Store(retail(), "software", {}).rows("SELECT model_id FROM metriglot.dashboards")
    assert [r["model_id"] for r in saved].count("software") == 8


def test_the_example_report_says_what_its_figures_show(retail):
    demo.add_reports(retail(), retail("metriglot_all"), DATA)
    demo.add_reports(retail(), retail("metriglot_all"), DATA)
    store = Store(retail(), "retail", {})
    chinese, english = store.rows(
        "SELECT title, content, results FROM metriglot.reports ORDER BY title"
    )
    assert chinese["title"] == "2026 年 11 月经营分析"
    for report in (english, chinese):
        content, results = report["content"], report["results"]
        figures = [f for s in content["sections"] for f in s["figures"]]
        assert len(figures) == len(results) == 12 and all(r["rows"] for r in results.values())
        text = str(content)

        def row(figure, *key, when="rows", results=results, figures=figures):
            found = results[figures[figure]["result"]]
            return next(r for r in found[when] if not key or key[0] in r.values())

        now, then = row(0), row(0, when="before")
        shenzhen, beijing = (row(2, n)["target_achievement"] for n in ("深圳南山店", "北京朝阳店"))
        jackets = [row(5, "jackets", when=w)["revenue"] for w in ("rows", "before")]
        german = [row(11, "Onlineshop Deutschland", when=w) for w in ("rows", "before")]
        visitors = [
            row(3, "2026-11-01")["visitors"],
            row(3, "2025-11-01", when="before")["visitors"],
        ]
        claims = [
            f"{now['revenue'] / then['revenue'] - 1:.1%}",
            f"{now['target_achievement']:.1%}",
            f"{now['gross_profit'] / then['gross_profit'] - 1:.1%}",
            f"{now['gross_margin']:.1%}",
            f"{shenzhen:.0%}",
            f"{beijing:.0%}",
            f"{1 - visitors[0] / visitors[1]:.0%}",
            f"{row(4, '2026-11-01')['conversion_rate']:.1%}",
            f"{row(7, 'jackets')['gross_margin']:.1%}",
            f"{row(9, 'Hiking Boots')['refund_rate']:.0%}",
            f"{row(11, '抖音旗舰店')['refund_rate']:.1%}",
        ]
        amounts = [jackets[1] - jackets[0], german[0]["ad_cost"] - german[1]["ad_cost"]]
        if report is english:
            claims += [f"¥{a / 1000:.0f},000" for a in amounts]
        else:
            claims += [f"{a / 10_000:.1f} 万元" for a in amounts]
        assert [c for c in claims if c not in text] == []


def test_logins_get_the_password_of_their_connection_string(admin_dsn):
    with psycopg.connect(admin_dsn) as conn:
        conn.execute("DROP ROLE IF EXISTS somebody")
        conn.execute("SAVEPOINT before")
        demo._create_login(conn, {"user": "somebody", "password": "x"}, DATA.LOGINS)
        known = "SELECT rolpassword FROM pg_authid WHERE rolname = %s"
        assert not conn.execute(known, ["somebody"]).fetchone()  # only the two of the demo
        conn.execute("ALTER ROLE metriglot_cn RENAME TO metriglot_old")
        demo._create_login(conn, {"user": "metriglot_cn", "password": "it's"}, DATA.LOGINS)
        assert conn.execute(known, ["metriglot_cn"]).fetchone()[0].startswith("SCRAM")
        conn.rollback()


def test_a_model_can_start_from_the_schema_alone(retail):
    data, _ = draft(retail("metriglot_all"), "retail", Limits())
    # Lookup tables are counted too, and those have no row-level security in this example.
    model = from_data(data | {"row_security": "open"})
    assert not any(t.id.startswith("sim") for t in model.tables)
    rows = Engine(model, retail("metriglot_all")).query(Query(measures=["stores_count"]))["rows"]
    assert rows == [{"stores_count": 20}]


def test_starting_from_a_schema_needs_an_administrator(monkeypatch):
    monkeypatch.delenv("METRIGLOT_ADMIN_PASSWORD", raising=False)
    for arguments in (["serve", "--http"], ["serve", "--schema", "shop", "--http"]):
        with pytest.raises(SystemExit):
            main(arguments)
