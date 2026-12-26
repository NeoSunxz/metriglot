"""Reports: written by the AI or by people, with numbers that only the server can put in."""

import json

import psycopg
from test_ask import COUNT, ask, claude  # noqa: F401
from test_builder import code, make, sign_in  # noqa: F401
from test_workspace import team  # noqa: F401

FEBRUARY = {"time": {"start": "2026-02-01", "end": "2026-02-28"}, "compare": "previous"}
STORES = {"measures": ["order_count", "refund_rate"], "dimensions": ["stores.name"]}


def content(*results, **more):
    figures = [{"result": r, "title": f"Figure {r}", "view": "bar"} for r in results]
    sections = [{"title": "Orders grew", "text": "By **half**.", "figures": figures}]
    return {"title": "February", "summary": "- **3** orders", "sections": sections} | more


def post(client, path, **body):
    return client.post(f"/api/{path}", json=body)


def listed(client):
    return client.get("/api/reports").json()["reports"]


def test_the_ai_writes_a_report_from_its_results(team):  # noqa: F811
    _, member, replies, requests = team
    dates = {"start": "2026-02-01", "end": "2026-02-28"}
    replies += [
        [("query", COUNT[1] | FEBRUARY), ("query", STORES | FEBRUARY), COUNT],
        [("write_report", content("r9"))],
        [("write_report", {"title": "no sections", "sections": "x"})],
        [("write_report", content("r1", "r2", **dates))],
        ["The report is ready."],
    ]
    events = ask(member, "Write a report about February")
    assert [e["type"] for e in events if e["type"] != "writing"] == (
        ["query"] * 3 + ["report", "text", "done"]
    )
    events = [e for e in events if e["type"] != "writing"]
    # The AI gets ids for its results, and changes that are calculated for it.
    results = requests[1]["messages"][-1]["content"]
    total, stores, _ = [json.loads(r["content"]) for r in results]
    assert (total["id"], stores["id"]) == ("r1", "r2")
    assert total["before"] == {
        "start": "2026-01-01", "end": "2026-01-31",
        "rows": [{"order_count": 1}], "changes": [{"order_count": "+100.0%"}],
    }  # fmt: skip
    mistakes = [json.loads(r["messages"][-1]["content"][0]["content"]) for r in requests[2:4]]
    assert "Known results: r1, r2, r3" in mistakes[0]["error"]["message"]
    assert mistakes[1]["error"]["code"] == "REQUEST_INVALID"

    (entry,) = listed(member)
    assert (entry["title"], entry["start"], entry["mine"]) == ("February", "2026-02-01", True)
    report = post(member, "report", id=events[3]["id"]).json()
    assert report["question"] == "Write a report about February" and report["ai_model"]
    # The third result was not used in a figure.
    assert report["results"].keys() == {"r1", "r2"}
    assert report["results"]["r1"]["before"] == [{"order_count": 1}]
    assert "SELECT" in report["results"]["r2"]["sql"]

    # A follow-up can ask for another version, so the AI sees what it wrote.
    replies += [["ok"]]
    ask(member, "Make it shorter", conversation=member.conversation)
    assert "By **half**." in requests[-1]["messages"][-1]["content"]


def test_an_improved_draft_replaces_the_first_one(team):  # noqa: F811
    _, member, replies, _ = team
    count = ("query", COUNT[1] | FEBRUARY)
    replies += [
        [count],
        [("write_report", content("r1"))],
        [count],
        [("write_report", content("r2", title="Checked"))],
        ["Done."],
        [count],
        [("write_report", content("r3", title="Next"))],
        ["Done."],
        [count],
        [("write_report", content("r3", "r4", title="Next, longer", replaces_last=True))],
        ["Done."],
    ]
    ask(member, "Write a report")
    (entry,) = listed(member)
    assert entry["title"] == "Checked"
    assert post(member, "report", id=entry["id"]).json()["results"].keys() == {"r2"}
    # A later question gets a report of its own.
    ask(member, "Another one", conversation=member.conversation)
    assert [r["title"] for r in listed(member)] == ["Next", "Checked"]
    # Unless it changes the last one, which can keep its figures.
    ask(member, "Add a figure", conversation=member.conversation)
    (entry, _) = listed(member)
    after = post(member, "report", id=entry["id"]).json()
    assert (after["title"], after["version"]) == ("Next, longer", 2)
    assert after["results"].keys() == {"r3", "r4"}
    assert post(member, "report/undo", id=entry["id"]).is_success
    before = post(member, "report", id=entry["id"]).json()
    assert before["title"] == "Next" and before["results"].keys() == {"r3"}


def test_numbers_stay_as_they_were_and_cannot_be_made_up(team, admin_dsn):  # noqa: F811
    _, member, *_ = team
    report = post(member, "report/save", **content()).json()["id"]
    assert code(post(member, "report/save", **content("r1"), id=report)) == "REQUEST_INVALID"
    added = post(member, "report/figure", id=report, request=COUNT[1]).json()
    # The member may only see China.
    assert (added["name"], added["result"]["rows"]) == ("r1", [{"order_count": 3}])
    made_up = content("r1") | {"results": {"r1": {"rows": [{"order_count": 99}]}}}
    assert code(post(member, "report/save", **made_up, id=report)) == "REQUEST_INVALID"
    assert post(member, "report/save", **content("r1"), id=report).is_success

    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute("UPDATE shop.orders SET status = 'held' WHERE status = 'paid'")
        try:
            found = post(member, "report", id=report).json()
        finally:
            conn.execute("UPDATE shop.orders SET status = 'paid' WHERE status = 'held'")
    assert found["results"]["r1"]["rows"] == [{"order_count": 3}]
    broken = {"measures": ["order_count"], "dimensions": ["stores.name", "orders.currency"]}
    response = post(member, "report/figure", id=report, request=broken, compare="year")
    assert code(response) == "REQUEST_INVALID"


def test_reports_are_private_until_shared_and_only_authors_edit(team):  # noqa: F811
    admin, member, *_ = team
    report = post(member, "report/save", **content()).json()["id"]
    assert listed(admin) == [] and code(post(admin, "report", id=report)) == "NOT_FOUND"
    assert post(member, "report/share", id=report, shared=True).is_success
    assert [(r["author"], r["mine"]) for r in listed(admin)] == [("李娜", False)]
    # A figure added by the administrator could show rows that the author may not see.
    assert code(post(admin, "report/figure", id=report, request=COUNT[1])) == "FORBIDDEN"
    assert code(post(admin, "report/save", **content(), id=report)) == "FORBIDDEN"
    copy = post(admin, "report/copy", id=report, title="Mine").json()["id"]
    assert post(admin, "report", id=copy).json()["mine"] is True
    # The copy is private again.
    assert [r["title"] for r in listed(member)] == ["February"]
    assert post(admin, "report/share", id=report, shared=False).is_success
    assert code(post(admin, "report/share", id=report, shared=True)) == "NOT_FOUND"
    assert post(member, "report/delete", id=report).is_success and listed(member) == []


def test_visitors_can_write_reports_but_not_share_them(make):  # noqa: F811
    visitor, other = make(), make()
    for client in (visitor, other):
        client.get("/api/me")
    report = post(visitor, "report/save", **content()).json()["id"]
    assert code(post(visitor, "report/share", id=report, shared=True)) == "SIGN_IN_REQUIRED"
    assert len(listed(visitor)) == 1 and listed(other) == []


def test_a_link_opens_a_report_without_an_account(team, make, admin_dsn):  # noqa: F811
    admin, member, *_ = team
    report = post(member, "report/save", **content()).json()["id"]
    post(member, "report/figure", id=report, request=COUNT[1])
    post(member, "report/save", **content("r1"), id=report)
    assert code(post(member, "report/link", id=report, days=7)) == "LINKS_NOT_ALLOWED"
    assert member.get("/api/me").json()["can_link"] is False
    settings = {"public_links": True}
    assert post(admin, "admin/settings/save", **settings).json()["public_links"] is True
    token = post(member, "report/link", id=report, days=7).json()["token"]

    stranger = make(demo=False)
    found = post(stranger, "public/report", token=token)
    seen = found.json()
    assert (seen["title"], seen["author"]) == ("February", "李娜")
    assert seen["results"]["r1"]["rows"] == [{"order_count": 3}]
    assert "SELECT" not in found.text and "orders" not in seen["results"]["r1"]["request"]
    assert not {"id", "owner", "question"} & seen.keys()
    assert post(member, "report", id=report).json()["link"]["opened"] == 1
    assert code(post(stranger, "public/report", token="guess")) == "LINK_ENDED"

    # A new link replaces the old one, and links end with the right to make them.
    newer = post(member, "report/link", id=report, days=30).json()["token"]
    assert code(post(stranger, "public/report", token=token)) == "LINK_ENDED"
    assert post(stranger, "public/report", token=newer).is_success
    post(admin, "admin/settings/save", public_links=False)
    assert code(post(stranger, "public/report", token=newer)) == "LINK_ENDED"
    post(admin, "admin/settings/save", public_links=True)
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        assert token not in str(conn.execute("SELECT * FROM metriglot.links").fetchall())
        conn.execute("UPDATE metriglot.links SET expires_at = now() - interval '1 minute'")
    assert code(post(stranger, "public/report", token=newer)) == "LINK_ENDED"
    last = post(member, "report/link", id=report, days=7).json()["token"]
    assert post(member, "report/link", id=report, days=0).json() == {"link": None}
    assert code(post(stranger, "public/report", token=last)) == "LINK_ENDED"
    # Only the author can hand out the numbers.
    post(member, "report/share", id=report, shared=True)
    assert code(post(admin, "report/link", id=report, days=7)) == "LINKS_NOT_ALLOWED"
