"""Pictures and tables that come with a question, favourites, and results as Excel files."""

import base64
import io
from datetime import date

import pytest
from openpyxl import Workbook, load_workbook
from test_ask import ask, claude  # noqa: F401
from test_builder import code, make, sign_in  # noqa: F401
from test_workspace import BY_CURRENCY, team  # noqa: F401

from metriglot.i18n import MetriglotError
from metriglot.sheets import read_sheet

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
TARGETS = "门店\t目标(万)\t备注\n上海店\t0.05\t新店\n 北京店 \t0.01\t\n广州店\t3\t\n"


def attach(client, name, content):
    data = base64.b64encode(content.encode() if isinstance(content, str) else content).decode()
    return client.post("/api/attachment/add", json={"name": name, "data": data})


def excel(*lines):
    book, out = Workbook(), io.BytesIO()
    book.create_sheet("second")
    for line in lines:
        book.active.append(line)
    book.save(out)
    return out.getvalue()


def test_tables_are_read_like_people_mean_them():
    found = read_sheet(
        "a.xlsx",
        excel(
            ["2026 targets"],
            ["Region", "Target", "Done", "Due", "Code", None],
            ["East", "¥1,200.50", "85%", date(2026, 11, 30), "007", None],
            [],
            ["West", 2, "9.5%", None, "008", None],
        ),
    )
    assert [(c["label"], c["type"]) for c in found["columns"]] == [
        ("Region", "string"),
        ("Target", "number"),
        ("Done", "number"),
        ("Due", "date"),
        ("Code", "string"),
    ]
    assert found["columns"][2]["format"] == "percent"
    assert [*found["rows"][0].values()] == ["East", 1200.5, 0.85, "2026-11-30", "007"]
    assert [*found["rows"][1].values()] == ["West", 2, 0.095, None, "008"]
    csv = read_sheet("a.csv", "区域,金额\n华东,3万\n华南,(20)\n".encode("gb18030"))
    assert [r["c2"] for r in csv["rows"]] == [30000, -20]
    long = read_sheet("a.csv", ("a,b\n" + "1,2\n" * 3000).encode())
    assert len(long["rows"]) == 2000 and long["truncated"]


@pytest.mark.parametrize("content", [b"", b"PK\x03\x04", b"only one line", b"\x00\x01\n\x02,\x03"])
def test_other_files_are_refused(content):
    with pytest.raises(MetriglotError) as e:
        read_sheet("x", content)
    assert e.value.code == "FILE_NOT_READ"


def test_a_table_is_compared_with_the_data(make, claude):  # noqa: F811
    assistant, replies, requests = claude
    client = sign_in(make(assistant=assistant))
    part = attach(client, "目标.csv", TARGETS).json()
    assert (part["type"], part["count"], part["rows"][0]["c2"]) == ("table", 3, 0.05)
    query = {"measures": ["revenue"], "dimensions": ["stores.name", "orders.currency"]}
    query["filters"] = [{"field": "orders.currency", "values": ["CNY"]}]
    query["time"] = {"start": "2026-01-01", "end": "2026-12-31"}
    wrong = {"table": "t1", "result": "r1", "title": "达成率", "factor": 10000}
    wrong |= {"match": [{"column": "c1", "field": "stores.name"}]}
    wrong |= {
        "calculate": [
            {"measure": "revenue", "column": "c2", "kind": "share", "label": "达成率"},
            {"measure": "revenue", "column": "c2", "kind": "difference", "label": "差额"},
        ]
    }
    by_store = query | {"dimensions": ["stores.name"]}
    right = wrong | {"result": "r2"}
    replies += [
        [("query", query), ("combine", wrong)],
        [("query", by_store), ("combine", right)],
        ["上海店没完成。[[r3]]"],
    ]
    events = ask(client, "哪家店没完成目标？", attachments=[part["id"]])
    assert events[1]["error"]["code"] == "REQUEST_INVALID"  # the currency was not matched
    found = events[3]
    assert (found["name"], found["title"], found["file"]) == ("r3", "达成率", "目标.csv")
    assert [c.get("label") for c in found["columns"]][2:] == ["目标(万)", "达成率", "差额"]
    assert [[*r.values()] for r in found["rows"]] == [
        ["上海店", 400, 500, 0.8, -100],
        ["北京店", 200, 100, 2, 100],
    ]
    asked = requests[0]["messages"][-1]["content"]
    assert "Attached table t1" in asked[0]["text"] and asked[1]["text"] == "哪家店没完成目标？"
    assert "广州店" in requests[2]["messages"][-1]["content"][1]["content"]

    # A follow-up can still use the table, and asking again keeps it.
    stored = client.post("/api/conversation", json={"id": client.conversation}).json()["messages"]
    assert stored[0]["parts"][0]["name"] == "目标.csv"
    replies += [["ok"], ["ok"]]
    ask(client, "And now?", conversation=client.conversation)
    assert "combine" in [t["name"] for t in requests[-1]["tools"]]
    again = {"replace": stored[0]["id"], "attachments": [part["id"]]}
    assert ask(client, "Again", conversation=client.conversation, **again)[-1]["type"] == "done"


def test_pictures_reach_only_models_that_see_and_only_their_owner(team):  # noqa: F811
    admin, member, replies, requests = team
    part = attach(member, "chart.png", PNG).json()
    assert part == {"type": "image", "id": part["id"], "name": "chart.png"}
    replies += [["I see."], ["Yes."]]
    ask(member, "What is this?", attachments=[part["id"]])
    picture = requests[0]["messages"][-1]["content"][0]
    assert picture["source"]["media_type"] == "image/png"
    assert "attached files" in requests[0]["system"][0]["text"]
    ask(member, "Sure?", conversation=member.conversation)
    assert "chart.png" in requests[1]["messages"][0]["content"][0]["text"]

    shown = member.get(f"/api/attachment/{part['id']}")
    assert (shown.content, shown.headers["content-type"]) == (PNG, "image/png")
    assert admin.get(f"/api/attachment/{part['id']}").status_code == 404
    assert code(ask(admin, "Mine?", attachments=[part["id"]])) == "NOT_FOUND"
    admin.workspace.builder.assistant.model = "blind"
    again = attach(member, "chart.png", PNG).json()["id"]
    assert code(ask(member, "And this?", attachments=[again], model="blind")) == "AI_CANNOT_SEE"

    member.post("/api/conversation/delete", json={"id": member.conversation})
    assert member.get(f"/api/attachment/{part['id']}").status_code == 404


def test_visitors_cannot_store_files(make):  # noqa: F811
    client = make()
    client.get("/api/me")
    assert attach(client, "a.png", PNG).status_code == 401


def test_favourites_belong_to_one_person(team):  # noqa: F811
    admin, member, _, _ = team
    for text in ("Revenue by month", "Refunds", "Refunds"):
        kept = member.post("/api/favorite", json={"text": text, "on": True}).json()["favorites"]
    assert [f["text"] for f in kept] == ["Refunds", "Revenue by month"]
    assert admin.get("/api/favorites").json() == {"favorites": []}
    left = member.post("/api/favorite", json={"text": "Refunds", "on": False}).json()["favorites"]
    assert [f["text"] for f in left] == ["Revenue by month"]


def test_results_become_excel_files_without_formulas(make):  # noqa: F811
    client = make()
    columns = [{"label": "Store"}, {"label": "Revenue", "format": "currency"}]
    columns += [{"label": "Rate", "format": "percent"}, {"label": "Month", "format": "date"}]
    rows = [["=1+1", 1200.5, 0.25, "2026-11-01"], ["B", None, None, None]]
    body = {"title": "Revenue: a/b?", "columns": columns, "rows": rows}
    assert client.post("/api/excel", json=body).status_code == 401
    client.get("/api/me")
    sheet = load_workbook(io.BytesIO(client.post("/api/excel", json=body).content)).active
    first, amount, rate, month = sheet[2]
    assert (first.value, first.data_type) == ("=1+1", "s")
    assert (amount.value, amount.number_format) == (1200.5, "#,##0.00")
    assert (rate.number_format, month.value.date()) == ("0.0%", date(2026, 11, 1))
