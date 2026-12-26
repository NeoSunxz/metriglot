"""Conversations, access keys and the query log. The AI service is replaced by a local server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import anthropic
import pytest
from test_builder import code, make, sign_in  # noqa: F401

from metriglot.assistant import DEEPSEEK_URL, OPENCODE_URL, Assistant


@pytest.fixture
def claude():
    """Answers each request with the next scripted reply, in the format of the Messages API."""
    replies, requests, headers = [], [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            headers.append(dict(self.headers))
            requests.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            reply = replies.pop(0)
            if isinstance(reply, int):
                self.send_response(reply)
                self.end_headers()
                self.wfile.write(b'{"type":"error","error":{"type":"x","message":"secret org"}}')
                return
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for event in stream(reply):
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())

    def stream(reply):
        message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "test"}
        message |= {"content": [], "stop_reason": None, "stop_sequence": None}
        message["usage"] = {"input_tokens": 1, "output_tokens": 1}
        yield {"type": "message_start", "message": message}
        stop = "end_turn"
        for i, block in enumerate(reply):
            if isinstance(block, str):
                start = {"type": "text", "text": ""}
                delta = {"type": "text_delta", "text": block}
            elif isinstance(block, dict):
                start = {"type": "thinking", "thinking": "", "signature": "sig"}
                delta = {"type": "thinking_delta", "thinking": block["thinking"]}
            else:
                stop = "tool_use"
                start = {"type": "tool_use", "id": f"tool_{i}", "name": block[0], "input": {}}
                delta = {"type": "input_json_delta", "partial_json": json.dumps(block[1])}
            yield {"type": "content_block_start", "index": i, "content_block": start}
            yield {"type": "content_block_delta", "index": i, "delta": delta}
            yield {"type": "content_block_stop", "index": i}
        delta = {"stop_reason": stop, "stop_sequence": None}
        yield {"type": "message_delta", "delta": delta, "usage": {"output_tokens": 1}}
        yield {"type": "message_stop"}

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = anthropic.Anthropic(
        api_key="test", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0
    )
    assistant = Assistant(client)
    assistant.seen_headers = headers
    yield assistant, replies, requests
    server.shutdown()
    server.server_close()


def ask(client, question="How many orders?", **extra):
    """The events of one answer. A visitor first gets a cookie, as in the browser."""
    client.get("/api/me")
    response = client.post("/api/chat", json={"text": question} | extra)
    if response.status_code != 200:
        return response
    start, *events = [json.loads(line) for line in response.text.splitlines()]
    assert start["type"] == "start"
    client.conversation = start["conversation"]["id"]
    return events


COUNT = ("query", {"measures": ["order_count"]})


def test_the_ai_queries_and_the_page_sees_how(make, claude):  # noqa: F811
    assistant, replies, requests = claude
    replies += [["Let me look. ", COUNT], ["There are **5** orders."]]
    client = sign_in(make(assistant=assistant))
    first, query, answer, done = ask(client)
    assert (first["text"], answer["text"]) == ("Let me look. ", "There are **5** orders.")
    assert query["rows"] == [{"order_count": 5}] and "'paid'" in query["sql"]
    assert done["type"] == "done" and not done["cut_off"]
    assert done["usage"] == {"input": 2, "cached": 0, "output": 2}
    result = requests[1]["messages"][-1]["content"][0]
    assert json.loads(result["content"])["rows"] == [{"order_count": 5}]
    assert "Paid orders" in requests[0]["system"][0]["text"]

    logged = client.get("/api/log").json()["queries"]
    assert len(logged) == 1
    entry = logged[0]
    assert (entry["source"], entry["who"], entry["rows"]) == ("page", "admin", 1)
    assert entry["question"] == "How many orders?" and entry["request"] == COUNT[1]


def test_answers_follow_the_chosen_login(make, claude):  # noqa: F811
    assistant, replies, _ = claude
    replies += [[COUNT], ["3"]]
    client = make(assistant=assistant)
    assert client.get("/api/me").json()["logins"] == ["metriglot_all", "metriglot_cn"]
    assert ask(client, login="metriglot_cn")[0]["rows"] == [{"order_count": 3}]
    assert code(ask(client, login="postgres")) == "UNKNOWN_LOGIN"


def test_mistakes_of_the_ai_are_returned_to_it(make, claude):  # noqa: F811
    assistant, replies, requests = claude
    bad = [("query", {"measures": ["profit"]}), ("query", {"nope": 1}), ("drop_table", {})]
    replies += [bad, ["Profit is not defined."]]
    events = ask(sign_in(make(assistant=assistant)), "What is the profit?")
    assert [e.get("error", {}).get("code") for e in events[:2]] == [
        "UNKNOWN_MEASURE",
        "REQUEST_INVALID",
    ]
    results = requests[1]["messages"][-1]["content"]
    assert len(results) == 3 and all(r["is_error"] for r in results)


def test_questions_without_a_query_are_logged_too(make, claude):  # noqa: F811
    assistant, replies, _ = claude
    replies += [["That is not defined."]]
    client = sign_in(make(assistant=assistant))
    ask(client, "What is the weather?")
    entry = client.get("/api/log").json()["queries"][0]
    assert (entry["question"], entry["request"]) == ("What is the weather?", None)


def test_provider_errors_are_explained_without_details(make, claude):  # noqa: F811
    assistant, replies, _ = claude
    client = make(assistant=assistant)
    for status, expected in (
        (401, "AI_KEY_REJECTED"),
        (402, "AI_NO_CREDIT"),
        (429, "AI_BUSY"),
        (503, "AI_BUSY"),
        (500, "AI_FAILED"),
    ):
        replies.append(status)
        event = ask(client)[0]
        assert event["error"]["code"] == expected and "secret" not in json.dumps(event)


def test_deepseek_is_preferred_and_gets_what_it_needs(make, claude, monkeypatch):  # noqa: F811
    local, replies, requests = claude
    for name in ("METRIGLOT_AI_MODEL", "DEEPSEEK_API_KEY", "OPENCODE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "claude-secret")
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "x-gateway: claude-secret")
    assert Assistant.from_environment().model == "claude-opus-5-5"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-key")
    assert DEEPSEEK_URL == "https://api.deepseek.com/anthropic"
    monkeypatch.setattr("metriglot.assistant.DEEPSEEK_URL", str(local.client.base_url))
    replies += [[{"thinking": "count orders"}, COUNT], ["5"]]
    client = make(assistant=Assistant.from_environment())
    assert client.get("/api/me").json()["ai"]["model"] == "deepseek-flash"
    events = ask(client)
    assert events[-1]["type"] == "done" and "count orders" not in json.dumps(events)
    sent = json.dumps(local.seen_headers)
    assert "ds-key" in sent and "claude-secret" not in sent
    # Without its thinking, DeepSeek refuses to continue after a tool call.
    assert requests[1]["messages"][1]["content"][0]["thinking"] == "count orders"
    assert "$ref" not in (tools := json.dumps(requests[0]["tools"])) and "$defs" not in tools


@pytest.mark.parametrize(("plan", "path"), [("", "/anthropic"), ("go", "/go/anthropic")])
def test_opencode_gets_what_it_needs(make, claude, monkeypatch, plan, path):  # noqa: F811
    local, replies, _ = claude
    for name in ("METRIGLOT_AI_MODEL", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "claude-secret")
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "x-gateway: claude-secret")
    monkeypatch.setenv("OPENCODE_API_KEY", "oc-key")
    monkeypatch.setenv("OPENCODE_PLAN", plan)
    assert OPENCODE_URL == "https://opencode.ai/inference"
    monkeypatch.setattr("metriglot.assistant.OPENCODE_URL", str(local.client.base_url).rstrip("/"))
    replies += [[COUNT], ["5"], ["6"]]
    assistant = Assistant.from_environment()
    assert assistant.client.base_url.path == f"{path}/"
    client = sign_in(make(assistant=assistant))
    ai = client.get("/api/me").json()["ai"]
    assert (ai["model"], len(ai["models"])) == ("deepseek-v4.1-flash", 5)
    assert ask(client)[-1]["type"] == "done"
    ask(client)
    sent = [{k.lower(): v for k, v in h.items()} for h in local.seen_headers]
    assert "claude-secret" not in json.dumps(sent)
    assert all(h["authorization"] == "Bearer oc-key" for h in sent)
    assert all(h["user-agent"].startswith("metriglot/") for h in sent)
    # One id for each conversation. Go refuses requests without it.
    first, second, other = (h["x-opencode-session"] for h in sent)
    assert first == second != other


def test_visitors_share_a_daily_limit(make, claude):  # noqa: F811
    assistant, replies, _ = claude
    replies += [["ok"]] * 101
    client = make(assistant=assistant)
    for _ in range(100):
        assert ask(client)[-1]["type"] == "done"
    assert code(ask(client)) == "AI_LIMIT_REACHED"
    assert ask(sign_in(client))[-1]["type"] == "done"


def test_asking_needs_a_sign_in_and_a_provider(make, claude):  # noqa: F811
    assistant, _, requests = claude
    assert code(ask(make(demo=False, assistant=assistant))) == "SIGN_IN_REQUIRED"
    client = make()
    assert client.get("/api/me").json()["ai"] is None
    assert code(ask(client)) == "AI_NOT_SET_UP"
    assert not requests


def agent(client, key=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
    body["params"] = {"name": "query", "arguments": COUNT[1]}
    headers = {"accept": "application/json, text/event-stream"}
    if key:
        headers["authorization"] = f"Bearer {key}"
    response = client.post("/mcp", json=body, headers=headers)
    if response.status_code != 200:
        return response
    return json.loads(response.json()["result"]["content"][0]["text"])["rows"][0]["order_count"]


def test_agents_need_a_key_that_decides_what_they_see(make):  # noqa: F811
    client = make(demo=False)
    assert agent(client).status_code == 401 and code(agent(client)) == "KEY_REQUIRED"
    for path in ("keys", "log"):
        assert code(client.get(f"/api/{path}")) == "SIGN_IN_REQUIRED"
    new = {"name": "Finance bot", "login": "metriglot_cn"}
    assert code(client.post("/api/key/create", json=new)) == "SIGN_IN_REQUIRED"

    sign_in(client)
    assert agent(client).status_code == 401  # the administrator's cookie is not a key
    created = client.post("/api/key/create", json=new).json()
    everything = client.post("/api/key/create", json=new | {"login": "metriglot_all"}).json()
    assert (agent(client, created["key"]), agent(client, everything["key"])) == (3, 5)
    assert code(client.post("/api/key/create", json=new | {"login": "x"})) == "UNKNOWN_LOGIN"

    keys = client.get("/api/keys").json()["keys"]
    assert created["key"] not in json.dumps(keys) and all(k["used_at"] for k in keys)
    entry = client.get("/api/log").json()["queries"][-1]
    assert (entry["source"], entry["who"], entry["login"]) == (
        "agent",
        "Finance bot",
        "metriglot_cn",
    )

    client.post("/api/key/delete", json={"id": keys[1]["id"]})
    assert code(agent(client, created["key"])) == "KEY_INVALID"
    assert agent(client, everything["key"]) == 5


def test_a_demo_is_open_but_wrong_keys_are_still_refused(make):  # noqa: F811
    client = make()
    assert agent(client) == 5
    assert code(agent(client, "mgl_wrong")) == "KEY_INVALID"
