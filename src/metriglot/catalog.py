"""The models that OpenCode offers now. They change every few weeks, so the list is not in here."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from threading import Lock, Thread
from urllib.request import Request, urlopen

FRESH = 3600  # seconds
RETRY = 60


@dataclass
class Catalog:
    url: str
    _models: list[dict] = field(default_factory=list)
    _until: float = 0
    _lock: Lock = field(default_factory=Lock)

    def models(self) -> list[dict]:
        """By company, newest first. Prices are US dollars for a million tokens.

        Only the first caller waits for the service. If it cannot be reached, this is the last
        known list, which may be empty.
        """
        if self._models and time.monotonic() >= self._until:
            self._until = time.monotonic() + RETRY
            Thread(target=self._read, daemon=True).start()
        elif not self._models:
            with self._lock:
                if time.monotonic() >= self._until:
                    self._read()
        return self._models

    def _read(self) -> None:
        try:
            # Python's own name is refused by many services.
            request = Request(self.url, headers={"User-Agent": "metriglot"})
            with urlopen(request, timeout=5) as response:
                self._models = _usable(json.load(response)["data"])
            self._until = time.monotonic() + FRESH
        except (OSError, ValueError, LookupError, TypeError, AttributeError):
            self._until = time.monotonic() + RETRY


def _usable(listed: list[dict]) -> list[dict]:
    found = []
    for m in sorted(listed, key=lambda m: m["release_date"], reverse=True):
        # Without tools a model cannot query. The free ones only answer OpenCode itself. The Codex
        # ones are made for programming, and most are withdrawn although they are still listed.
        if m["type"] != "chat" or not m["capabilities"].get("tools", {}).get("supported"):
            continue
        price = m["cost"]["text"]
        if not price["input"]["price"] or "codex" in m["id"]:
            continue
        found.append(
            {
                "id": m["id"],
                "name": m["name"],
                "company": (m.get("canonical_id") or "").rpartition("/")[0],
                "input": price["input"]["price"],
                "output": price["output"]["price"],
                "images": "image/jpeg" in (m.get("modalities") or {}).get("input", []),
            }
        )
    return sorted(found, key=lambda m: m["company"])
