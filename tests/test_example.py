"""The larger example used by the demo."""

import psycopg
import pytest
from conftest import SHOP
from psycopg.conninfo import make_conninfo

from metriglot.builder import Builder, Check, load_checks
from metriglot.cli import main
from metriglot.compiler import Query
from metriglot.engine import Engine
from metriglot.model import from_data, load
from metriglot.postgres import Limits, check_live, draft

RETAIL = SHOP.parent / "retail"


@pytest.fixture(scope="module")
def retail(dsn, admin_dsn):
    """In its own database, because it uses the same schema name as the small example."""
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS metriglot_retail")
        conn.execute("CREATE DATABASE metriglot_retail")
    seed = (RETAIL / "seed.sql").read_text(encoding="utf-8")
    seed = "\n".join(x for x in seed.splitlines() if not x.startswith("CREATE ROLE"))
    with psycopg.connect(make_conninfo(admin_dsn, dbname="metriglot_retail")) as conn:
        conn.execute(seed)
    yield lambda user: make_conninfo(admin_dsn, dbname="metriglot_retail", user=user)
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("DROP DATABASE metriglot_retail WITH (FORCE)")


def test_known_numbers_and_their_causes(retail):
    model = load(RETAIL / "model.yaml")
    check_live(retail("metriglot_all"), model, Limits())
    builder = Builder(Engine(model, retail("metriglot_all")))
    results = [builder._check(model, Check(**c)) for c in load_checks(RETAIL / "model.yaml")]
    assert [r["status"] for r in results] == ["match", "differs", "differs", "match"]
    assert [r["hints"][0]["cause"] for r in results[1:3]] == ["timezone", "condition"]


def test_refunds_of_one_product_stand_out(retail):
    request = {"measures": ["refund_rate"], "dimensions": ["stores.country", "products.name"]}
    request["time"] = {"start": "2026-10-01", "end": "2026-11-30"}
    engine = Engine(load(RETAIL / "model.yaml"), retail("metriglot_all"))
    top = engine.query(Query.model_validate(request))["rows"][0]
    assert (top["stores.country"], top["products.name"]) == ("DE", "Hiking Boots")
    assert round(top["refund_rate"], 3) == 0.349


def test_a_model_can_start_from_the_schema_alone(retail):
    data, _ = draft(retail("metriglot_all"), "shop", Limits())
    # Lookup tables are counted too, and those have no row-level security in this example.
    model = from_data(data | {"row_security": "open"})
    assert {t.id for t in model.tables} == {"orders", "products", "refunds", "stores", "visits"}
    rows = Engine(model, retail("metriglot_all")).query(Query(measures=["orders_count"]))["rows"]
    assert rows == [{"orders_count": 6000}]


def test_starting_from_a_schema_needs_an_administrator(monkeypatch):
    monkeypatch.delenv("METRIGLOT_ADMIN_PASSWORD", raising=False)
    for arguments in (["serve", "--http"], ["serve", "--schema", "shop", "--http"]):
        with pytest.raises(SystemExit):
            main(arguments)
