import copy
import json

import psycopg
import pytest
from conftest import SHOP
from starlette.testclient import TestClient

from metriglot.builder import Builder, load_checks
from metriglot.engine import Engine
from metriglot.model import load
from metriglot.server import build_app
from metriglot.store import Store
from metriglot.workspace import Workspace

HOST = "demo.example.com"
PASSWORD = "correct horse battery"


@pytest.fixture
def make(dsn, admin_dsn):
    """Start a server with the builder. Drafts and versions are empty at first."""
    login = dsn("metriglot_all")
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS metriglot CASCADE")
    clients = []

    def start(demo=True, store=True, assistant=None, model=None):
        model = model or load(SHOP / "model.yaml")
        builder = Builder(
            Engine(model, login),
            store=Store(admin_dsn, model.id, model.to_data()) if store else None,
            password=PASSWORD,
            demo=demo,
            checks=load_checks(SHOP / "model.yaml"),
            compare_dsns=[dsn("metriglot_cn")],
            secure_cookie=True,
            assistant=assistant,
        )
        app = build_app(builder.engine, HOST, builder)
        client = TestClient(app, base_url=f"https://{HOST}", headers={"accept-language": "en"})
        client.__enter__()
        client.workspace = Workspace(builder)
        clients.append(client)
        return client

    yield start
    for client in clients:
        client.__exit__(None, None, None)


def sign_in(client):
    assert client.post("/api/login", json={"password": PASSWORD}).status_code == 200
    return client


def without_condition(model):
    model = copy.deepcopy(model)
    next(m for m in model["measures"] if m["id"] == "revenue").pop("where")
    return model


def code(response):
    return response.json()["error"]["code"]


def test_visitors_can_try_changes_but_not_keep_them(make):
    client = make()
    state = client.get("/api/state").json()
    assert (state["admin"], state["published"]) == (False, state["draft"]["model"])
    changed = without_condition(state["published"])
    body = {"model": changed, "measure": "revenue"}
    rows = client.post("/api/preview", json=body).json()["rows"]
    assert rows == [
        {"orders.currency": "CNY", "revenue": 1599},
        {"orders.currency": "EUR", "revenue": 120},
    ]
    for path in ("draft", "publish"):
        assert client.post(f"/api/{path}", json={"model": changed}).status_code == 401
    assert client.post("/api/rollback", json={"version": 1}).status_code == 401
    assert client.get("/api/state").json()["published"] == state["published"]


def test_visitors_cannot_reach_other_tables_or_drop_row_security(make):
    client = make()
    model = client.get("/api/state").json()["published"]
    roles = {"id": "roles", "schema": "pg_catalog", "table": "pg_roles", "primary_key": ["oid"]}
    roles["dimensions"] = [{"id": "name", "column": "rolname"}]
    attacks = [
        model | {"tables": [*model["tables"], roles]},
        model | {"row_security": "open"},
        model | {"measures": model["measures"] * 20},
    ]
    for attack in attacks:
        for path, extra in (
            ("preview", {"measure": "order_count"}),
            ("values", {"field": "stores.name"}),
            ("relationships", {}),
            ("check", {}),
            ("diff", {}),
        ):
            response = client.post(f"/api/{path}", json={"model": attack} | extra)
            assert code(response) == "NOT_ALLOWED_IN_DEMO", path


def test_without_demo_mode_everything_needs_a_sign_in(make):
    client = make(demo=False)
    assert code(client.get("/api/state")) == "SIGN_IN_REQUIRED"
    model = load(SHOP / "model.yaml").to_data()
    for path in ("validate", "preview", "values", "relationships", "check", "diff"):
        assert client.post(f"/api/{path}", json={"model": model}).status_code == 401
    assert sign_in(client).get("/api/state").json()["admin"] is True
    client.post("/api/logout", json={})
    assert client.get("/api/state").status_code == 401


def test_sign_in_is_limited_and_cookies_cannot_be_forged(make):
    client = make()
    for owner in ("admin", "user:1", "guest:x", "", "admin."):
        client.cookies.set("metriglot_session", f"{owner}.9999999999." + "0" * 64)
        assert client.get("/api/state").json()["admin"] is False
    for _ in range(5):
        assert code(client.post("/api/login", json={"password": "wrong"})) == "WRONG_PASSWORD"
    # Even the right password has to wait now.
    assert code(client.post("/api/login", json={"password": PASSWORD})) == "TOO_MANY_ATTEMPTS"


def test_requests_from_forms_on_other_sites_are_refused(make):
    client = sign_in(make())
    response = client.post(
        "/api/publish", content='{"model": {}}', headers={"content-type": "text/plain"}
    )
    assert code(response) == "REQUEST_INVALID"


def test_publish_changes_what_the_ai_sees_and_can_be_undone(make):
    def ask(client):
        arguments = {"measures": ["revenue"], "dimensions": ["orders.currency"]}
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
        body["params"] = {"name": "query", "arguments": arguments}
        accept = {"accept": "application/json, text/event-stream"}
        result = client.post("/mcp", json=body, headers=accept).json()["result"]
        return json.loads(result["content"][0]["text"])["rows"][0]["revenue"]

    client = sign_in(make())
    published = client.get("/api/state").json()["published"]
    changed = without_condition(published)
    assert client.post("/api/draft", json={"model": changed, "checks": []}).status_code == 200
    assert ask(client) == 600

    diff = client.post("/api/diff", json={"model": changed}).json()
    kinds = {c["measure"]: c["change"] for c in diff["changes"]}
    assert kinds == {"revenue": "changed", "average_order_value": "affected"}

    result = client.post("/api/publish", json={"model": changed, "note": "all orders"}).json()
    assert [v["version"] for v in result["versions"]] == [2, 1]
    assert ask(client) == 1599
    # A restart keeps the published version and the draft.
    again = sign_in(make())
    assert ask(again) == 1599
    assert again.get("/api/state").json()["draft"]["model"] == changed

    result = client.post("/api/rollback", json={"version": 1}).json()
    assert result["versions"][0]["note"] == "= 1"
    assert ask(client) == 600
    assert code(client.post("/api/rollback", json={"version": 99})) == "VERSION_NOT_FOUND"


def test_the_file_counts_until_a_version_is_published(make, admin_dsn):
    data = sign_in(make()).get("/api/state").json()["published"]
    changed = without_condition(data)
    assert Store(admin_dsn, "shop", changed).get() == changed
    store = Store(admin_dsn, "shop", data)
    assert store.get() == data and len(store.versions()) == 1
    store.publish(data, "ours")
    assert Store(admin_dsn, "shop", changed).get() == data


def test_first_requests_at_once_know_every_login(model, dsn, monkeypatch):
    seen = []

    def slow(given, _limits):
        seen.append(dict(builder._logins))  # what another request would find now
        return given

    monkeypatch.setattr("metriglot.postgres.login_name", slow)
    builder = Builder(Engine(model, dsn), compare_dsns=["a", "b"])
    assert list(builder.logins) == [dsn, "a", "b"] and seen == [{}] * 3


def test_invalid_or_broken_models_are_not_published(make):
    client = sign_in(make())
    model = client.get("/api/state").json()["published"]
    cycle = copy.deepcopy(model)
    cycle["measures"].append({"id": "x", "formula": "[x] + 1"})
    assert code(client.post("/api/publish", json={"model": cycle})) == "FORMULA_CYCLE"
    missing = copy.deepcopy(model)
    missing["tables"][0]["dimensions"].append({"id": "nope", "column": "nope"})
    assert code(client.post("/api/publish", json={"model": missing})) == "DATABASE_ERROR"
    assert len(client.get("/api/state").json()["versions"]) == 1


def test_known_numbers_explain_differences(make):
    client = make()
    draft = client.get("/api/state").json()["draft"]
    everything = {"measure": "revenue", "currency": "CNY", "expected": 1599}
    body = {"model": draft["model"], "checks": [*draft["checks"], everything]}
    data = client.post("/api/check", json=body).json()
    assert [r["status"] for r in data["results"]] == [
        "differs",
        "match",
        "match",
        "empty",
        "differs",
    ]
    assert (data["results"][0]["actual"], data["results"][0]["difference"]) == (100, 300)
    assert data["results"][0]["hints"] == [{"cause": "timezone", "timezone": "Asia/Shanghai"}]
    assert data["results"][4]["hints"] == [{"cause": "condition", "measure": "revenue"}]
    assert {a["login"]: a["value"] for a in data["access"]} == {
        "metriglot_all": 5,
        "metriglot_cn": 3,
    }


def test_catalog_values_and_relationships(make, admin_dsn):
    client = make()
    state = client.get("/api/state").json()
    assert [t["table"] for t in state["catalog"]] == ["orders", "refunds", "stores"]
    body = {"model": state["published"], "field": "orders.status"}
    assert client.post("/api/values", json=body).json()["values"] == ["cancelled", "paid"]
    body = {"model": state["published"]}
    assert client.post("/api/relationships", json=body).json()["results"] == ["ok", "ok"]
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("ALTER TABLE shop.refunds DROP CONSTRAINT refunds_store_id_fkey")
        conn.execute("INSERT INTO shop.refunds VALUES (99, 42, '2026-02-03', 1, 'EUR')")
        try:
            results = client.post("/api/relationships", json=body).json()["results"]
        finally:
            conn.execute("DELETE FROM shop.refunds WHERE id = 99")
            conn.execute(
                "ALTER TABLE shop.refunds ADD FOREIGN KEY (store_id) REFERENCES shop.stores"
            )
    assert results == ["ok", "unmatched"]


def test_page_is_served_with_a_strict_policy(make):
    client = make()
    page = client.get("/model/")
    assert "app.js" in page.text and "default-src 'self'" in page.headers["content-security-policy"]
    messages = client.get("/model/i18n.json").json()
    assert messages["en"].keys() == messages["zh-CN"].keys()
    assert client.get("/model/style.css").status_code == 200
    assert client.get("/model/app.js").status_code == 200
    front = client.get("/")
    assert front.status_code == 200
    assert "frame-ancestors 'none'" in front.headers["content-security-policy"]
