import json

import pytest
from conftest import SHOP
from starlette.testclient import TestClient

from metriglot.engine import Engine
from metriglot.model import load
from metriglot.server import build_app, build_http_server, http_options, run_http

HOST = "demo.example.com"


@pytest.fixture
def client(dsn):
    engine = Engine(load(SHOP / "model.yaml"), dsn("metriglot_all"))
    app = build_http_server(engine, HOST).streamable_http_app(**http_options(HOST))
    with TestClient(app, base_url=f"https://{HOST}") as c:
        yield c


def call(client, **headers):
    arguments = {"measures": ["order_count"]}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
    body["params"] = {"name": "query", "arguments": arguments}
    accept = {"accept": "application/json, text/event-stream"}
    return client.post("/mcp", json=body, headers=accept | headers)


def test_query_over_http(client):
    response = call(client)
    assert response.status_code == 200, response.text
    content = response.json()["result"]["content"][0]["text"]
    assert json.loads(content)["rows"] == [{"order_count": 5}]


def test_other_hosts_and_origins_are_refused(client):
    assert call(client, host="evil.example").status_code == 421
    assert call(client, origin="https://evil.example").status_code == 403


def test_home_page_language_and_health(client):
    assert "营收" in client.get("/", headers={"accept-language": "zh-CN,zh;q=0.9"}).text
    page = client.get("/?lang=en").text
    assert "Revenue" in page and f"https://{HOST}/mcp" in page
    assert client.get("/health").json() == {"status": "ok"}


def test_a_container_listens_on_every_address_but_still_checks_the_host(dsn, monkeypatch):
    engine = Engine(load(SHOP / "model.yaml"), dsn("metriglot_all"))
    started = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **options: started.update(options, app=app))
    run_http(engine, 8000, None)
    assert started["host"] == "127.0.0.1"
    for host, status in (("localhost:8090", 200), ("evil.example:8090", 421)):
        run_http(engine, 8000, None, listen="0.0.0.0")
        assert started["host"] == "0.0.0.0"
        with TestClient(started["app"], base_url=f"http://{host}") as c:
            assert call(c).status_code == status


def test_agents_in_the_local_network_can_be_allowed():
    engine = Engine(load(SHOP / "model.yaml"), "")
    app = build_app(engine, allow_host="192.168.1.20")
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    accept = {"accept": "application/json, text/event-stream"}
    for host, status in (("192.168.1.20", 200), ("localhost", 200), ("192.168.1.21", 421)):
        with TestClient(app, base_url=f"http://{host}:8090") as c:
            assert c.post("/mcp", json=body, headers=accept).status_code == status
        app = build_app(engine, allow_host="192.168.1.20")
