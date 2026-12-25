"""Locale fallback and translated messages."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from functools import cache
from importlib import resources

BASE_LOCALE = "en"


def match_locale(requested: str | None, available: Iterable[str], default: str) -> str:
    """Pick the best available locale.

    Order: exact, then shorter tags (zh-Hans-CN -> zh-Hans -> zh), then any locale of the
    same language (zh-TW -> zh-CN), then the default.
    """
    by_key = {loc.lower(): loc for loc in available}
    parts = (requested or default).replace("_", "-").lower().split("-")
    for end in range(len(parts), 0, -1):
        if found := by_key.get("-".join(parts[:end])):
            return found
    for key in sorted(by_key):
        if key.split("-")[0] == parts[0]:
            return by_key[key]
    return default


def pick(texts: Mapping[str, str], locale: str | None, default: str) -> str | None:
    """Return the text for a locale, or None when there is no usable translation."""
    if not texts:
        return None
    return texts.get(match_locale(locale, texts, default)) or next(iter(texts.values()))


@cache
def catalogs() -> dict[str, dict[str, str]]:
    folder = resources.files("metriglot") / "locales"
    return {
        f.name.removesuffix(".json"): json.loads(f.read_text(encoding="utf-8"))
        for f in folder.iterdir()
        if f.name.endswith(".json")
    }


class MetriglotError(Exception):
    """An error with a stable code. The message is translated on output."""

    def __init__(self, code: str, **params: object) -> None:
        self.code = code
        self.params = params
        super().__init__(self.message())

    def message(self, locale: str | None = None) -> str:
        cats = catalogs()
        template = cats[match_locale(locale, cats, BASE_LOCALE)].get(self.code)
        return (template or cats[BASE_LOCALE][self.code]).format(**self.params)

    def to_dict(self, locale: str | None = None) -> dict:
        params = {k: v if isinstance(v, int | str) else str(v) for k, v in self.params.items()}
        return {"code": self.code, "message": self.message(locale), "params": params}
