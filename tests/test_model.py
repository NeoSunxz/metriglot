import pytest
import yaml
from conftest import SHOP

from metriglot.i18n import MetriglotError, catalogs, match_locale
from metriglot.model import parse


def edited(change) -> str:
    data = yaml.safe_load((SHOP / "model.yaml").read_text(encoding="utf-8"))
    change(data)
    return yaml.safe_dump(data, allow_unicode=True)


def add_measure(**measure):
    return lambda d: d["measures"].append(measure)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda d: d.pop("row_security"), "MODEL_INVALID"),
        (lambda d: d.update(timezone="Mars/Base"), "MODEL_INVALID"),
        (lambda d: d.update(typo=1), "MODEL_INVALID"),
        (add_measure(id="revenue", table="orders", agg="count"), "DUPLICATE_ID"),
        (add_measure(id="x", table="orders", agg="sum"), "MODEL_INVALID"),
        (add_measure(id="x", table="orders", agg="count", balance=True), "MODEL_INVALID"),
        (add_measure(id="x", formula="[order_count]", balance=True), "MODEL_INVALID"),
        (add_measure(id="x", table="nope", agg="count"), "UNKNOWN_TABLE"),
        (add_measure(id="x", formula="[nope] + 1"), "UNKNOWN_MEASURE"),
        (add_measure(id="x", formula="[x] + 1"), "FORMULA_CYCLE"),
        (add_measure(id="x", formula="[revenue] +"), "FORMULA_SYNTAX"),
        (add_measure(id="x", formula="[revenue]; DROP TABLE t"), "FORMULA_SYNTAX"),
        (add_measure(id="x", formula="pg_sleep(1)"), "FORMULA_SYNTAX"),
        (add_measure(id="x", formula="(" * 100 + "1" + ")" * 100), "FORMULA_SYNTAX"),
        (lambda d: d["relationships"][0].update(to_column="name"), "RELATIONSHIP_TARGET_NOT_KEY"),
        (lambda d: d["relationships"].append(d["relationships"][0]), "AMBIGUOUS_PATH"),
        (
            lambda d: d["relationships"].append(
                {"table": "stores", "column": "id", "to": "orders", "to_column": "id"}
            ),
            "RELATIONSHIP_CYCLE",
        ),
    ],
)
def test_invalid_models_are_rejected(change, code):
    with pytest.raises(MetriglotError) as e:
        parse(edited(change))
    assert e.value.code == code


def test_locale_fallback():
    available = ["en", "zh-CN", "pt"]
    assert match_locale("zh-cn", available, "en") == "zh-CN"
    assert match_locale("zh_TW", available, "en") == "zh-CN"
    assert match_locale("pt-BR", available, "en") == "pt"
    assert match_locale("ja", available, "en") == "en"
    assert match_locale(None, available, "en") == "en"


def test_every_language_has_the_same_messages():
    placeholders = {
        loc: {k: sorted(set(__import__("re").findall(r"{(\w+)}", v))) for k, v in cat.items()}
        for loc, cat in catalogs().items()
    }
    assert set(placeholders) >= {"en", "zh-CN"}
    assert all(p == placeholders["en"] for p in placeholders.values())


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("销售额", "revenue"),
        ("Turnover", "revenue"),
        ("aov", "average_order_value"),
        ("ＡＯＶ", "average_order_value"),
        ("店铺", "stores.name"),
    ],
)
def test_search_in_any_language(model, text, expected):
    assert model.search(text)[0]["id"] == expected


def test_describe_is_localized_and_hides_physical_names(model):
    zh = {m["id"]: m for m in model.describe("zh-CN")["measures"]}
    assert zh["revenue"]["label"] == "营收"
    assert zh["refund_rate"]["fields"] == ["stores.name", "stores.country"]
    assert model.describe("fr")["label"] == "Online shop"
    assert "column" not in str(model.describe())


def test_formulas_that_grow_exponentially_are_refused():
    def change(data):
        previous = "revenue"
        for i in range(60):
            data["measures"].append({"id": f"x{i}", "formula": f"[{previous}] + [{previous}]"})
            previous = f"x{i}"

    with pytest.raises(MetriglotError) as e:
        parse(edited(change))
    assert e.value.code == "FORMULA_TOO_LARGE"


def test_values_are_translated_and_found_by_name():
    def change(d):
        country = d["tables"][2]["dimensions"][1]
        country["values"] = {"DE": {"en": "Germany", "zh-CN": "德国"}, "JP": {"zh-CN": "日本"}}

    model = parse(edited(change))
    fields = {f["id"]: f for f in model.describe("zh-CN")["fields"]}
    assert fields["stores.country"]["values"] == {"DE": "德国", "JP": "日本"}
    assert "values" not in fields["stores.name"]
    english = {f["id"]: f for f in model.describe("en")["fields"]}
    assert english["stores.country"]["values"] == {"DE": "Germany", "JP": "JP"}
    for text in ("德国", "germany", "DE"):
        hit = model.search(text, "zh-CN")[0]
        assert (hit["kind"], hit["id"], hit["value"]) == ("value", "stores.country", "DE")
        assert hit["label"] == "德国"
