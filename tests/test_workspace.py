"""Accounts, conversations, feedback and administration."""

import json

import psycopg
import pytest
from conftest import SHOP
from test_ask import COUNT, ask, claude  # noqa: F401
from test_builder import code, make, sign_in  # noqa: F401

from metriglot.catalog import Catalog
from metriglot.model import load

BY_CURRENCY = {"measures": ["revenue"], "dimensions": ["orders.currency"]}


@pytest.fixture
def team(make, claude):  # noqa: F811
    """An administrator, and a member who may only see China."""
    assistant, replies, requests = claude
    admin = sign_in(make(demo=False, assistant=assistant))
    new = {"username": "Li.Na", "name": "李娜", "role": "member", "login": "metriglot_cn"}
    assert admin.post("/api/admin/user/save", json=new | {"password": "a long one"}).is_success
    member = make(demo=False, assistant=assistant)
    enter(member, "li.na", "a long one")
    return admin, member, replies, requests


def enter(client, username, password):
    response = client.post("/api/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text


def listed(client):
    return client.get("/api/conversations").json()["conversations"]


def test_members_see_only_the_rows_of_their_own_login(team):
    admin, member, replies, _ = team
    me = member.get("/api/me").json()
    assert (me["user"]["role"], me["user"]["name"], me["logins"]) == ("member", "李娜", [])
    replies += [[COUNT], ["3"], [COUNT], ["5"]]
    # Asking for another login does not help.
    assert ask(member, login="metriglot_all")[0]["rows"] == [{"order_count": 3}]
    assert ask(admin)[0]["rows"] == [{"order_count": 5}]
    entry = admin.get("/api/log").json()["queries"][-1]
    assert (entry["who"], entry["login"]) == ("li.na", "metriglot_cn")


def test_members_cannot_administer_or_change_the_model(team):
    admin, member, *_ = team
    model = admin.get("/api/state").json()["published"]
    for path in ("overview", "users", "feedback", "settings"):
        assert code(member.get(f"/api/admin/{path}")) == "FORBIDDEN"
    for path in ("state", "keys", "log"):
        assert code(member.get(f"/api/{path}")) == "FORBIDDEN"
    for path in ("publish", "draft", "preview"):
        body = {"model": model} | ({"measure": "revenue"} if path == "preview" else {})
        assert code(member.post(f"/api/{path}", json=body)) == "FORBIDDEN"


def test_visitors_cannot_use_what_needs_an_account(make):  # noqa: F811
    client = make()
    client.get("/api/me")
    for path in ("overview", "users", "feedback", "settings"):
        assert code(client.get(f"/api/admin/{path}")) == "SIGN_IN_REQUIRED"
    closed = make(demo=False)
    assert closed.get("/api/me").json()["user"] is None
    for path in ("conversations", "dashboards"):
        assert code(closed.get(f"/api/{path}")) == "SIGN_IN_REQUIRED"


def test_accounts_can_be_changed_and_switched_off(team):
    admin, member, *_ = team
    new = {"username": "li.na", "name": "Li", "role": "member", "login": "metriglot_cn"}
    assert code(admin.post("/api/admin/user/save", json=new | {"password": "x" * 8})) == (
        "USERNAME_TAKEN"
    )
    reserved = new | {"username": "Admin", "password": "x" * 8}
    assert code(admin.post("/api/admin/user/save", json=reserved)) == "USERNAME_TAKEN"
    wrong = {"current": "wrong", "new": "another one"}
    assert code(member.post("/api/password", json=wrong)) == "WRONG_PASSWORD"
    old = dict(member.cookies)["metriglot_session"]
    assert member.post("/api/password", json=wrong | {"current": "a long one"}).is_success
    assert member.get("/api/me").json()["user"]["name"] == "李娜"
    # The new password ended the older session.
    member.cookies.clear()
    member.cookies.set("metriglot_session", old)
    assert member.get("/api/me").json()["user"] is None
    enter(member, "li.na", "another one")

    person = admin.get("/api/admin/users").json()["users"][0]
    assert "password" not in person
    off = new | {"id": person["id"], "active": False}
    assert admin.post("/api/admin/user/save", json=off).is_success
    assert member.get("/api/me").json()["user"] is None
    again = member.post("/api/login", json={"username": "li.na", "password": "another one"})
    assert code(again) == "WRONG_PASSWORD"


def test_conversations_are_kept_and_private(team):
    admin, member, replies, requests = team
    replies += [["Let me look. ", COUNT], ["There are **3**."], ["By month it grows."]]
    ask(member, "How many orders do we have?")
    conversation = member.conversation
    ask(member, "And by month?", conversation=conversation)

    # The follow-up reaches the AI with the earlier answer and what it was based on.
    sent = requests[-1]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[1]["content"] == "There are **3**."
    assert sent[2]["content"].startswith("And by month?") and "order_count" in sent[2]["content"]

    assert [c["title"] for c in listed(member)] == ["How many orders do we have?"]
    messages = member.post("/api/conversation", json={"id": conversation}).json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"] * 2
    kinds = [p["type"] for p in messages[1]["parts"]]
    assert kinds == ["text", "query", "text"] and messages[1]["content"] == "There are **3**."
    assert messages[1]["parts"][1]["rows"] == [{"order_count": 3}]

    body = {"id": conversation}
    assert listed(admin) == []
    for path in ("conversation", "conversation/delete"):
        assert code(admin.post(f"/api/{path}", json=body)) == "NOT_FOUND"
    assert code(ask(admin, conversation=conversation)) == "NOT_FOUND"
    change = body | {"title": "Orders", "pinned": True}
    assert member.post("/api/conversation/change", json=change).is_success
    assert (listed(member)[0]["title"], listed(member)[0]["pinned"]) == ("Orders", True)
    assert member.post("/api/conversation/delete", json=body).is_success
    assert listed(member) == []


def test_asking_again_replaces_the_old_answer(team):
    _, member, replies, _ = team
    replies += [["one"], ["two"]]
    ask(member, "first")
    body = {"id": member.conversation}
    question = member.post("/api/conversation", json=body).json()["messages"][0]["id"]
    ask(member, "second", conversation=member.conversation, replace=question)
    messages = member.post("/api/conversation", json=body).json()["messages"]
    assert [m["content"] for m in messages] == ["second", "two"]


def test_a_stopped_or_failed_answer_is_kept(team):
    from metriglot.accounts import User
    from metriglot.workspace import ChatBody

    admin, member, replies, _ = team
    replies += [500, ["Partly ", COUNT], ["never read"]]
    assert ask(member)[0]["error"]["code"] == "AI_FAILED"
    messages = member.post("/api/conversation", json={"id": member.conversation}).json()
    assert messages["messages"][1]["status"] == "error"

    workspace = member.workspace
    events = workspace.chat(
        User("user:1", "member", "", "li.na", "metriglot_cn"), ChatBody(text="Q"), None
    )
    conversation = next(events)["conversation"]["id"]
    assert next(events)["type"] == "text"
    events.close()
    rows = workspace.store.rows(
        "SELECT status, content FROM metriglot.messages WHERE conversation_id = %s ORDER BY id",
        [conversation],
    )
    assert [(r["status"], r["content"]) for r in rows] == [("done", "Q"), ("stopped", "Partly")]


def test_feedback_and_overview_show_what_to_improve(team):
    admin, member, replies, _ = team
    replies += [[COUNT], ["3"], ["Profit is not defined."]]
    message = ask(member)[-1]["message_id"]
    ask(member, "What is the profit?")
    body = {"message": message, "rating": -1, "comment": "too low"}
    assert member.post("/api/feedback", json=body).is_success
    assert code(admin.post("/api/feedback", json=body)) == "NOT_FOUND"  # not their answer
    found = admin.get("/api/admin/feedback").json()["feedback"]
    assert [(f["name"], f["question"], f["comment"]) for f in found] == [
        ("李娜", "How many orders?", "too low")
    ]
    data = admin.get("/api/admin/overview").json()
    assert (data["totals"]["questions"], data["totals"]["people"]) == (2, 1)
    assert data["totals"]["unhelpful"] == 1 and data["totals"]["tokens"] == 6
    assert len(data["days"]) == 30 and data["days"][-1]["questions"] == 2
    assert [u["question"] for u in data["unanswered"]] == ["What is the profit?"]
    assert data["measures"] == [{"id": "order_count", "n": 1, "label": "Paid orders"}]
    assert data["people"][0]["name"] == "李娜"


def test_the_start_page_suggests_the_questions_of_the_model(make):  # noqa: F811
    questions = [{"en": "Which store sold most?", "zh-CN": "哪家店卖得最好？"}, {"en": "Refunds?"}]
    model = load(SHOP / "model.yaml").model_copy(update={"questions": questions})
    client = sign_in(make(model=model, demo=False))
    me = client.get("/api/me", headers={"accept-language": "zh-CN"}).json()
    assert me["starters"] == ["哪家店卖得最好？", "Refunds?"]
    assert me["model"]["lookups"] == ["stores"]
    settings = {"starters": ["Orders this year?"]}
    assert client.post("/api/admin/settings/save", json=settings).is_success
    assert client.get("/api/me").json()["starters"] == ["Orders this year?"]


def test_settings_reach_the_ai_and_limit_members(team):
    admin, member, replies, requests = team
    settings = {"notes": "Peak season is October to December.", "daily_questions": 1}
    settings |= {"model": "claude-haiku-5-5", "starters": ["Orders this year?", " "]}
    saved = admin.post("/api/admin/settings/save", json=settings).json()
    assert saved["starters"] == ["Orders this year?"]
    assert member.get("/api/me").json()["starters"] == ["Orders this year?"]
    replies += [["ok"], ["ok"], ["ok"]]
    ask(member)
    assert requests[-1]["model"] == "claude-haiku-5-5"
    assert "Peak season" in requests[-1]["system"][0]["text"]
    assert code(ask(member)) == "AI_LIMIT_REACHED"
    ask(admin, model="claude-sonnet-5-5")
    assert requests[-1]["model"] == "claude-sonnet-5-5"
    ask(admin, model="something-expensive")
    assert requests[-1]["model"] == "claude-haiku-5-5"
    replies.append(402)
    assert code(admin.post("/api/admin/ai/test", json={"model": "claude-haiku-5-5"})) == (
        "AI_NO_CREDIT"
    )


def entry(name, price=1.0, **changes):
    out = {"id": name, "name": name.title(), "canonical_id": f"maker/{name}", "type": "chat"}
    out |= {"release_date": "2026-12-01", "capabilities": {"tools": {"supported": True}}}
    return out | {"cost": {"text": {"input": {"price": price}, "output": {"price": 2}}}} | changes


def test_the_live_model_list_is_offered(team, claude, tmp_path):  # noqa: F811
    assistant = claude[0]
    admin, member, replies, requests = team
    source = tmp_path / "models.json"
    offered = [
        entry("good"),
        entry("costly", 30, modalities={"input": ["text", "image/jpeg"]}),
        entry("newer", release_date="2026-12-20"),
        entry("free", 0),
        entry("some-codex"),
        entry("picture", type="image"),
        entry("no-tools", capabilities={}),
    ]
    source.write_text(json.dumps({"data": offered}))
    assistant.model, assistant.known = "good", ["good", "withdrawn"]
    assistant.catalog = Catalog(source.as_uri())

    ai = admin.get("/api/me").json()["ai"]
    assert [m["id"] for m in ai["models"]] == ["good", "newer", "costly"]
    assert ai["models"][2] == {
        "id": "costly",
        "name": "Costly",
        "company": "maker",
        "input": 30,
        "output": 2,
        "images": True,
        "recommended": False,
    }
    assert not ai["models"][0]["images"]
    assert [m["id"] for m in member.get("/api/me").json()["ai"]["models"]] == ["good"]

    replies += [["ok"]] * 3
    ask(member, model="costly")
    ask(admin, model="costly")
    admin.post("/api/admin/settings/save", json={"model": "newer"})
    ask(member)
    assert [r["model"] for r in requests] == ["good", "costly", "newer"]

    # The last known list stays when the service cannot be reached.
    source.unlink()
    assistant.catalog._read()
    assert len(assistant.models()) == 3


def test_visitors_of_a_demo_do_not_see_each_other(make, claude):  # noqa: F811
    assistant, replies, _ = claude
    replies += [["ok"]]
    one, other = make(assistant=assistant), make(assistant=assistant)
    ask(one, "mine")
    assert [c["title"] for c in listed(one)] == ["mine"]
    other.get("/api/me")
    assert listed(other) == []


def test_what_visitors_leave_behind_does_not_pile_up(make, admin_dsn, monkeypatch):  # noqa: F811
    monkeypatch.setattr("metriglot.workspace.GUEST_KEPT", 2)
    visitor = make()
    visitor.get("/api/me")

    def titles():
        return [r["title"] for r in visitor.get("/api/dashboards").json()["dashboards"]]

    def save(title):
        board = {"title": title, "items": [{"title": "x", "request": BY_CURRENCY}]}
        assert visitor.post("/api/dashboard/save", json=board).is_success

    for title in "abc":
        save(title)
    assert titles() == ["c", "b"]
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("UPDATE metriglot.dashboards SET updated_at = now() - interval '8 days'")
    save("d")
    assert titles() == ["d"]
